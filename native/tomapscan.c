/* Lecteur de dossiers de Tomap — lecture seule, plusieurs fils en parallèle.
 *
 * Il ne fait que LISTER les dossiers (noms, tailles, dates) : aucun fichier n'est ouvert en écriture,
 * modifié, déplacé ni supprimé. Python récupère les listes par paquets avec tm_next().
 *
 * Windows : cl /O2 /MT /LD tomapscan.c /Fe:tomapscan.dll
 * Linux (développement) : gcc -O2 -shared -fPIC -pthread tomapscan.c -o tomapscan.so
 */
#ifdef _WIN32
  #define WIN32_LEAN_AND_MEAN
  #include <windows.h>
  #define EXPORT __declspec(dllexport)
  typedef wchar_t xchar;
  #define XLEN wcslen
  #define XSEP L'\\'
  #define XDOT L'.'
#else
  #define _GNU_SOURCE
  #include <dirent.h>
  #include <errno.h>
  #include <fcntl.h>
  #include <pthread.h>
  #include <sys/stat.h>
  #include <time.h>
  #include <unistd.h>
  #define EXPORT __attribute__((visibility("default")))
  typedef char xchar;
  #define XLEN strlen
  #define XSEP '/'
  #define XDOT '.'
#endif
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

typedef uint32_t u32;
typedef uint64_t u64;

#define KEEP_MIN (16 * 1024)      /* fichiers plus petits : regroupés par extension */
#define HARD_MIN (128 * 1024)     /* dossier Windows : on cherche les fichiers à plusieurs noms */
#define EXT_MAX 12

/* ------------------------------------------------------------------ verrous */
#ifdef _WIN32
typedef CRITICAL_SECTION Lock;
typedef CONDITION_VARIABLE Cond;
#define lock_init(l) InitializeCriticalSectionAndSpinCount(l, 2000)
#define lock_free(l) DeleteCriticalSection(l)
#define lock(l) EnterCriticalSection(l)
#define unlock(l) LeaveCriticalSection(l)
#define cond_init(c) InitializeConditionVariable(c)
#define cond_free(c) ((void)0)
#define cond_one(c) WakeConditionVariable(c)
#define cond_all(c) WakeAllConditionVariable(c)
static void cond_wait(Cond *c, Lock *l, u32 ms) { SleepConditionVariableCS(c, l, ms); }
#else
typedef pthread_mutex_t Lock;
typedef pthread_cond_t Cond;
#define lock_init(l) pthread_mutex_init(l, NULL)
#define lock_free(l) pthread_mutex_destroy(l)
#define lock(l) pthread_mutex_lock(l)
#define unlock(l) pthread_mutex_unlock(l)
#define cond_init(c) pthread_cond_init(c, NULL)
#define cond_free(c) pthread_cond_destroy(c)
#define cond_one(c) pthread_cond_signal(c)
#define cond_all(c) pthread_cond_broadcast(c)
static void cond_wait(Cond *c, Lock *l, u32 ms) {
    struct timespec t;
    clock_gettime(CLOCK_REALTIME, &t);
    t.tv_sec += ms / 1000;
    t.tv_nsec += (long)(ms % 1000) * 1000000L;
    if (t.tv_nsec >= 1000000000L) { t.tv_sec++; t.tv_nsec -= 1000000000L; }
    pthread_cond_timedwait(c, l, &t);
}
#endif

/* ------------------------------------------------------------------ structures */
typedef struct Job {
    struct Job *next;
    u32 id;
    u32 len;                /* longueur du chemin (sans le zéro final) */
    xchar path[1];
} Job;

/* En-tête d'un paquet : un dossier. Suivent, dans l'ordre :
 * u64 taille[nfile], taille[next], taille[nhard], inode[nhard] ; u32 date[nfile], nombre[next], date[nhard] ;
 * puis les noms (sous-dossiers, fichiers, extensions, fichiers à plusieurs noms) séparés par un caractère nul. */
typedef struct {
    u32 total, id, flags, first_sub;
    u32 nsub, nfile, next, nhard;
    u32 links, cloud_n, sparse_n, small_last;
    u64 cloud_b, sparse_saved, slack;
    u32 text, dev;
} Head;

typedef struct Blob { struct Blob *next; Head h; } Blob;   /* les données suivent l'en-tête */

typedef struct {
    Lock mu;
    Cond work, out;
    Job *stack;
    Blob *head, *tail;
    u64 queued;
    u32 next_id;
    int active, over, threads;
    volatile int cancel;
    u32 cluster;
    xchar *winp;            /* préfixe du dossier Windows, ou NULL */
    size_t winp_len;
#ifdef _WIN32
    HANDLE th[64];
#else
    pthread_t th[64];
#endif
} Ctx;

typedef struct { void *p; size_t n, cap; } Buf;            /* tableau extensible */

static int grow(Buf *b, size_t more) {
    if (b->n + more <= b->cap) return 1;
    size_t c = b->cap ? b->cap * 2 : 4096;
    while (c < b->n + more) c *= 2;
    void *p = realloc(b->p, c);
    if (!p) return 0;
    b->p = p;
    b->cap = c;
    return 1;
}
static int put(Buf *b, const void *src, size_t n) {
    if (!n) return 1;
    if (!grow(b, n)) return 0;
    memcpy((char *)b->p + b->n, src, n);
    b->n += n;
    return 1;
}
static int put64(Buf *b, u64 v) { return put(b, &v, 8); }
static int put32(Buf *b, u32 v) { return put(b, &v, 4); }
static int put_name(Buf *b, const xchar *s, size_t len) {
    static const xchar zero = 0;
    return put(b, s, len * sizeof(xchar)) && put(b, &zero, sizeof(xchar));
}

typedef struct { u64 size; u32 count; u32 hash; int len; xchar s[EXT_MAX]; } Ext;

typedef struct {            /* mémoire de travail d'un fil, réutilisée d'un dossier à l'autre */
    Buf subs, names, exts, hnames, fsize, flast, hsize, hino, hlast, path;
    Ext *ext;
    u32 next, ext_cap;
    u32 *slots, nslots;
} Work;

/* ------------------------------------------------------------------ petits fichiers regroupés par extension */
static int ext_add(Work *w, const xchar *name, size_t len, u64 size) {
    xchar e[EXT_MAX];
    int n = 0;
    size_t i = len;
    while (i > 0 && name[i - 1] != XDOT) i--;
    if (i > 1 && len - i + 1 <= EXT_MAX) {                   /* « .gitignore » n'a pas d'extension */
        for (size_t k = i - 1; k < len; k++) {
            xchar c = name[k];
            e[n++] = (c >= 'A' && c <= 'Z') ? (xchar)(c + 32) : c;
        }
    }
    u32 h = 2166136261u;
    for (int k = 0; k < n; k++) h = (h ^ (u32)e[k]) * 16777619u;
    if (w->next * 2 >= w->nslots) {                           /* agrandit la table */
        u32 ns = w->nslots ? w->nslots * 2 : 64;
        u32 *s = (u32 *)realloc(w->slots, ns * sizeof(u32));
        if (!s) return 0;
        w->slots = s;
        w->nslots = ns;
        memset(s, 0, ns * sizeof(u32));
        for (u32 k = 0; k < w->next; k++) {
            u32 j = w->ext[k].hash & (ns - 1);
            while (s[j]) j = (j + 1) & (ns - 1);
            s[j] = k + 1;
        }
    }
    u32 j = h & (w->nslots - 1);
    while (w->slots[j]) {
        Ext *x = &w->ext[w->slots[j] - 1];
        if (x->hash == h && x->len == n && !memcmp(x->s, e, n * sizeof(xchar))) {
            x->size += size;
            x->count++;
            return 1;
        }
        j = (j + 1) & (w->nslots - 1);
    }
    if (w->next == w->ext_cap) {
        u32 c = w->ext_cap ? w->ext_cap * 2 : 64;
        Ext *x = (Ext *)realloc(w->ext, c * sizeof(Ext));
        if (!x) return 0;
        w->ext = x;
        w->ext_cap = c;
    }
    Ext *x = &w->ext[w->next++];
    x->size = size;
    x->count = 1;
    x->hash = h;
    x->len = n;
    memcpy(x->s, e, n * sizeof(xchar));
    w->slots[j] = w->next;
    return 1;
}

static int add_file(Ctx *c, Work *w, Head *h, const xchar *name, size_t len, u64 size, u32 last) {
    if (size > 700) h->slack += (c->cluster - size % c->cluster) % c->cluster;
    if (size < KEEP_MIN) {
        if (last > h->small_last) h->small_last = last;
        return ext_add(w, name, len, size);
    }
    h->nfile++;
    return put64(&w->fsize, size) && put32(&w->flast, last) && put_name(&w->names, name, len);
}
static int add_hard(Work *w, Head *h, const xchar *name, size_t len, u64 size, u32 last, u64 ino) {
    h->nhard++;
    return put64(&w->hsize, size) && put64(&w->hino, ino) && put32(&w->hlast, last) && put_name(&w->hnames, name, len);
}

/* ------------------------------------------------------------------ lecture d'un dossier */
#ifdef _WIN32
static u32 unix_time(FILETIME f) {
    u64 v = ((u64)f.dwHighDateTime << 32) | f.dwLowDateTime;
    v /= 10000000ull;
    return v > 11644473600ull ? (u32)(v - 11644473600ull) : 0;
}
/* chemin complet dans w->path : dossier + \ + nom */
static wchar_t *full(Work *w, Job *j, const wchar_t *name, size_t len) {
    w->path.n = 0;
    if (!put(&w->path, j->path, j->len * sizeof(wchar_t))) return NULL;
    if (j->path[j->len - 1] != L'\\' && !put(&w->path, L"\\", sizeof(wchar_t))) return NULL;
    if (!put_name(&w->path, name, len)) return NULL;
    return (wchar_t *)w->path.p;
}
static int list(Ctx *c, Work *w, Job *j, Head *h) {
    WIN32_FIND_DATAW d;
    wchar_t *p = full(w, j, L"*", 1);
    if (!p) return 0;
    HANDLE f = FindFirstFileExW(p, FindExInfoBasic, &d, FindExSearchNameMatch, NULL, FIND_FIRST_EX_LARGE_FETCH);
    if (f == INVALID_HANDLE_VALUE) {
        if (GetLastError() != ERROR_FILE_NOT_FOUND) h->flags |= 1;
        return 1;
    }
    int in_win = c->winp && j->len >= c->winp_len && !_wcsnicmp(j->path, c->winp, c->winp_len) &&
                 (j->path[c->winp_len] == 0 || j->path[c->winp_len] == L'\\');
    int ok = 1;
    do {
        const wchar_t *n = d.cFileName;
        size_t len = wcslen(n);
        DWORD at = d.dwFileAttributes;
        if (at & FILE_ATTRIBUTE_REPARSE_POINT) {
            /* jonctions et liens symboliques : ignorés, sinon les mêmes fichiers seraient comptés deux fois.
               Les fichiers OneDrive ont d'autres étiquettes et sont bien comptés. */
            if (d.dwReserved0 & 0x20000000) { h->links++; continue; }
        }
        if (at & FILE_ATTRIBUTE_DIRECTORY) {
            if (n[0] == L'.' && (len == 1 || (len == 2 && n[1] == L'.'))) continue;
            h->nsub++;
            ok = put_name(&w->subs, n, len);
            continue;
        }
        u64 size = ((u64)d.nFileSizeHigh << 32) | d.nFileSizeLow;
        /* OneDrive, fichier « en ligne uniquement » : ne prend pas de place ici */
        if (at & (FILE_ATTRIBUTE_OFFLINE | 0x40000 | 0x400000)) { h->cloud_n++; h->cloud_b += size; continue; }
        if (at & (FILE_ATTRIBUTE_SPARSE_FILE | FILE_ATTRIBUTE_COMPRESSED)) {
            wchar_t *fp = full(w, j, n, len);
            DWORD hi = 0, lo;
            if (!fp) { ok = 0; break; }
            SetLastError(0);
            lo = GetCompressedFileSizeW(fp, &hi);
            if (lo != INVALID_FILE_SIZE || GetLastError() == 0) {
                u64 real = ((u64)hi << 32) | lo;
                if (real < size) { h->sparse_n++; h->sparse_saved += size - real; size = real; }
            }
        }
        u32 last = unix_time(d.ftLastWriteTime), born = unix_time(d.ftCreationTime);
        if (born > last) last = born;            /* un fichier copié garde son ancienne date */
        if (in_win && size >= HARD_MIN) {
            wchar_t *fp = full(w, j, n, len);
            BY_HANDLE_FILE_INFORMATION bi;
            HANDLE fh;
            if (!fp) { ok = 0; break; }
            fh = CreateFileW(fp, FILE_READ_ATTRIBUTES, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL,
                             OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_BACKUP_SEMANTICS, NULL);
            if (fh != INVALID_HANDLE_VALUE) {
                BOOL got = GetFileInformationByHandle(fh, &bi);
                CloseHandle(fh);
                if (got && bi.nNumberOfLinks > 1) {
                    h->dev = bi.dwVolumeSerialNumber;
                    ok = add_hard(w, h, n, len, size, last, ((u64)bi.nFileIndexHigh << 32) | bi.nFileIndexLow);
                    continue;
                }
            }
        }
        ok = add_file(c, w, h, n, len, size, last);
    } while (ok && !c->cancel && FindNextFileW(f, &d));
    FindClose(f);
    return ok;
}
#else
static int list(Ctx *c, Work *w, Job *j, Head *h) {
    int fd = open(j->path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    DIR *dir = fd >= 0 ? fdopendir(fd) : NULL;
    struct dirent *e;
    struct stat s;
    int ok = 1;
    if (!dir) { if (fd >= 0) close(fd); h->flags |= 1; return 1; }
    while (ok && !c->cancel && (e = readdir(dir))) {
        const char *n = e->d_name;
        size_t len = strlen(n);
        if (n[0] == '.' && (len == 1 || (len == 2 && n[1] == '.'))) continue;
        if (fstatat(fd, n, &s, AT_SYMLINK_NOFOLLOW)) continue;
        if (S_ISLNK(s.st_mode)) { h->links++; continue; }
        if (S_ISDIR(s.st_mode)) { h->nsub++; ok = put_name(&w->subs, n, len); continue; }
        if (!S_ISREG(s.st_mode)) continue;
        if (s.st_nlink > 1) { h->dev = (u32)s.st_dev; ok = add_hard(w, h, n, len, s.st_size, (u32)s.st_mtime, s.st_ino); continue; }
        ok = add_file(c, w, h, n, len, s.st_size, (u32)s.st_mtime);
    }
    closedir(dir);
    return ok;
}
#endif

/* ------------------------------------------------------------------ fil de lecture */
static Blob *pack(Work *w, Head *h) {
    for (u32 i = 0; i < w->next; i++) if (!put_name(&w->exts, w->ext[i].s, w->ext[i].len)) return NULL;
    h->next = w->next;
    h->text = (u32)(w->subs.n + w->names.n + w->exts.n + w->hnames.n);
    size_t n64 = (size_t)h->nfile + h->next + 2 * (size_t)h->nhard, n32 = (size_t)h->nfile + h->next + h->nhard;
    size_t size = sizeof(Head) + n64 * 8 + n32 * 4 + h->text;
    size = (size + 7) & ~(size_t)7;
    if (size > 0xFFFFFFF0u) return NULL;
    Blob *b = (Blob *)malloc(offsetof(Blob, h) + size);
    if (!b) return NULL;
    h->total = (u32)size;
    b->next = NULL;
    b->h = *h;
    char *q = (char *)&b->h + sizeof(Head);
    #define COPY(src, n) do { if (n) memcpy(q, src, n); q += (n); } while (0)
    COPY(w->fsize.p, w->fsize.n);
    for (u32 i = 0; i < w->next; i++) COPY(&w->ext[i].size, 8);
    COPY(w->hsize.p, w->hsize.n);
    COPY(w->hino.p, w->hino.n);
    COPY(w->flast.p, w->flast.n);
    for (u32 i = 0; i < w->next; i++) COPY(&w->ext[i].count, 4);
    COPY(w->hlast.p, w->hlast.n);
    COPY(w->subs.p, w->subs.n);
    COPY(w->names.p, w->names.n);
    COPY(w->exts.p, w->exts.n);
    COPY(w->hnames.p, w->hnames.n);
    #undef COPY
    return b;
}

static void reader(Ctx *c) {
    Work w;
    memset(&w, 0, sizeof w);
    lock(&c->mu);
    for (;;) {
        while (!c->stack && c->active > 0 && !c->cancel) cond_wait(&c->work, &c->mu, 500);
        if (!c->stack || c->cancel) break;
        Job *j = c->stack;
        c->stack = j->next;
        c->active++;
        unlock(&c->mu);

        Head h;
        memset(&h, 0, sizeof h);
        h.id = j->id;
        w.subs.n = w.names.n = w.exts.n = w.hnames.n = w.fsize.n = w.flast.n = w.hsize.n = w.hino.n = w.hlast.n = 0;
        if (w.next) memset(w.slots, 0, w.nslots * sizeof(u32));
        w.next = 0;
        int ok = list(c, &w, j, &h);
        Blob *b = ok ? pack(&w, &h) : NULL;
        /* prépare les sous-dossiers à lire (dans l'ordre : le premier trouvé sera lu en premier) */
        Job *first = NULL, **link = &first;
        if (b) {
            const xchar *s = (const xchar *)w.subs.p;
            int sep = j->path[j->len - 1] != XSEP;
            for (u32 i = 0; i < h.nsub; i++) {
                size_t n = XLEN(s);
                Job *k = (Job *)malloc(sizeof(Job) + (j->len + sep + n) * sizeof(xchar));
                if (!k) { b->h.flags |= 2; break; }
                memcpy(k->path, j->path, j->len * sizeof(xchar));
                if (sep) k->path[j->len] = XSEP;
                memcpy(k->path + j->len + sep, s, (n + 1) * sizeof(xchar));
                k->len = (u32)(j->len + sep + n);
                k->id = i;
                k->next = NULL;
                *link = k;
                link = &k->next;
                s += n + 1;
            }
        }
        free(j);

        lock(&c->mu);
        c->active--;
        if (b) {
            /* numéros donnés ici : un dossier arrive toujours dans la file avant ses sous-dossiers */
            b->h.first_sub = c->next_id;
            for (Job *k = first; k; k = k->next) k->id += c->next_id;
            c->next_id += h.nsub;
            *link = c->stack;
            c->stack = first ? first : c->stack;
            if (c->tail) c->tail->next = b; else c->head = b;
            c->tail = b;
            c->queued += b->h.total;
            if (h.nsub > 1) cond_all(&c->work);
            if (c->queued >= 262144) cond_one(&c->out);
        } else c->cancel = 2;                                 /* plus de mémoire */
        if (!c->stack && c->active == 0) cond_all(&c->work);
    }
    if (--c->threads == 0) { c->over = 1; cond_all(&c->out); }
    cond_all(&c->work);
    unlock(&c->mu);
    Buf *all[] = { &w.subs, &w.names, &w.exts, &w.hnames, &w.fsize, &w.flast, &w.hsize, &w.hino, &w.hlast, &w.path };
    for (size_t i = 0; i < sizeof all / sizeof *all; i++) free(all[i]->p);
    free(w.ext);
    free(w.slots);
}
#ifdef _WIN32
static DWORD WINAPI entry(LPVOID p) {
    SetThreadErrorMode(SEM_FAILCRITICALERRORS | SEM_NOOPENFILEERRORBOX, NULL);
    SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_BELOW_NORMAL);   /* le PC reste fluide */
    reader((Ctx *)p);
    return 0;
}
#else
static void *entry(void *p) { reader((Ctx *)p); return NULL; }
#endif

/* ------------------------------------------------------------------ interface pour Python */
static xchar *copy(const xchar *s) {
    size_t n = (XLEN(s) + 1) * sizeof(xchar);
    xchar *r = (xchar *)malloc(n);
    if (r) memcpy(r, s, n);
    return r;
}

EXPORT int tm_version(void) { return 1; }

EXPORT void *tm_start(const xchar *root, const xchar *windir, int threads, u32 cluster) {
    Ctx *c = (Ctx *)calloc(1, sizeof(Ctx));
    size_t n = XLEN(root);
    if (!c || !n) { free(c); return NULL; }
    Job *j = (Job *)malloc(sizeof(Job) + n * sizeof(xchar));
    if (!j) { free(c); return NULL; }
    memcpy(j->path, root, (n + 1) * sizeof(xchar));
    j->len = (u32)n;
    j->id = 0;
    j->next = NULL;
    lock_init(&c->mu);
    cond_init(&c->work);
    cond_init(&c->out);
    c->stack = j;
    c->next_id = 1;
    c->cluster = cluster ? cluster : 4096;
    if (windir && *windir) { c->winp = copy(windir); c->winp_len = XLEN(windir); }
    if (threads < 1) threads = 1;
    if (threads > 64) threads = 64;
    lock(&c->mu);
    for (int i = 0; i < threads; i++) {
#ifdef _WIN32
        HANDLE t = CreateThread(NULL, 0, entry, c, 0, NULL);
        if (!t) break;
#else
        pthread_t t;
        if (pthread_create(&t, NULL, entry, c)) break;
#endif
        c->th[c->threads++] = t;
    }
    int started = c->threads;
    unlock(&c->mu);
    if (!started) { free(j); free(c->winp); free(c); return NULL; }
    return c;
}

/* Copie dans buf les paquets prêts. > 0 : octets écrits ; 0 : rien pour l'instant ; -1 : terminé ;
 * -n (n > cap) : le prochain paquet demande n octets. */
EXPORT int64_t tm_next(void *ctx, char *buf, u64 cap, u32 wait_ms) {
    Ctx *c = (Ctx *)ctx;
    lock(&c->mu);
    if (c->queued < 262144 && !c->over) cond_wait(&c->out, &c->mu, wait_ms);
    Blob *b = c->head;
    if (!b) {
        int over = c->over;
        unlock(&c->mu);
        return over ? -1 : 0;
    }
    if (b->h.total > cap) { int64_t need = b->h.total; unlock(&c->mu); return -need; }
    /* détache les paquets qui tiennent, puis copie hors du verrou */
    u64 n = 0;
    Blob *last = NULL;
    for (Blob *k = b; k && n + k->h.total <= cap; k = k->next) { n += k->h.total; last = k; }
    c->head = last->next;
    if (!c->head) c->tail = NULL;
    last->next = NULL;
    c->queued -= n;
    unlock(&c->mu);
    while (b) {
        Blob *k = b->next;
        memcpy(buf, &b->h, b->h.total);
        buf += b->h.total;
        free(b);
        b = k;
    }
    return (int64_t)n;
}

EXPORT void tm_cancel(void *ctx) {
    Ctx *c = (Ctx *)ctx;
    lock(&c->mu);
    if (!c->cancel) c->cancel = 1;
    cond_all(&c->work);
    unlock(&c->mu);
}

/* Attend la fin des fils et libère tout. Renvoie 2 si la mémoire a manqué. */
EXPORT int tm_free(void *ctx, int nthreads) {
    Ctx *c = (Ctx *)ctx;
    tm_cancel(ctx);
    for (int i = 0; i < nthreads && i < 64; i++) {
        if (!c->th[i]) continue;
#ifdef _WIN32
        WaitForSingleObject(c->th[i], INFINITE);
        CloseHandle(c->th[i]);
#else
        pthread_join(c->th[i], NULL);
#endif
    }
    int r = c->cancel;
    for (Job *j = c->stack; j;) { Job *k = j->next; free(j); j = k; }
    for (Blob *b = c->head; b;) { Blob *k = b->next; free(b); b = k; }
    lock_free(&c->mu);
    cond_free(&c->work);
    cond_free(&c->out);
    free(c->winp);
    free(c);
    return r;
}
