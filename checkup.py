"""Check-up du PC : collecte (lecture seule), analyse des causes de lenteur, enregistrement en direct.

Rien n'est modifié sur le PC : on lit des informations Windows (WMI/CIM, journaux d'événements,
registre) via PowerShell, et l'activité en direct via psutil.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone

try:
    import psutil
except Exception:  # l'app reste utilisable sans psutil (mode dégradé)
    psutil = None

IS_WIN = os.name == "nt"
NO_WINDOW = 0x08000000 if IS_WIN else 0

STEPS = [
    ("sys", "Système et processeur"),
    ("ram", "Mémoire vive"),
    ("disks", "Disques et santé"),
    ("gpu", "Carte graphique et écrans"),
    ("devices", "Pilotes et périphériques"),
    ("startup", "Programmes au démarrage"),
    ("events", "Journaux d'erreurs (14 jours)"),
    ("live", "Activité en ce moment"),
]

# --------------------------------------------------------------------------- collecte Windows
SNAPSHOT_PS = r'''
$ErrorActionPreference = 'SilentlyContinue'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$out = $args[0]
$PSDefaultParameterValues = @{ 'Get-CimInstance:OperationTimeoutSec' = 25 }
$Rep = [ordered]@{}
function Save { try { [IO.File]::WriteAllText($out, (ConvertTo-Json -InputObject $Rep -Depth 6 -Compress), (New-Object System.Text.UTF8Encoding($false))) } catch {} }
function Step($s) { Save; $Rep.reached = $s; [Console]::Out.WriteLine('STEP:' + $s); [Console]::Out.Flush() }
function D($d) { if ($d) { try { return $d.ToString('o') } catch { return $null } } return $null }
function S($v) { if ($null -eq $v) { return '' } return ("$v").Trim() }
function Grab([scriptblock]$b) { try { return (& $b) } catch { return $null } }
function Xd($e) { $h = @{}; try { foreach ($d in ([xml]$e.ToXml()).Event.EventData.Data) { $h[$d.Name] = $d.'#text' } } catch {}; return $h }

Step 'sys'
$Rep.admin = Grab { ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator) }
$os = Get-CimInstance Win32_OperatingSystem
$Rep.os = [ordered]@{
  caption = (S $os.Caption); version = (S $os.Version); build = (S $os.BuildNumber); arch = (S $os.OSArchitecture)
  boot = (D $os.LastBootUpTime); install = (D $os.InstallDate)
  ram_total_kb = $os.TotalVisibleMemorySize; ram_free_kb = $os.FreePhysicalMemory
}
$Rep.cpu = @(Get-CimInstance Win32_Processor | ForEach-Object {
  [ordered]@{ name = (S $_.Name); cores = $_.NumberOfCores; threads = $_.NumberOfLogicalProcessors; max_mhz = $_.MaxClockSpeed; cur_mhz = $_.CurrentClockSpeed; load = $_.LoadPercentage }
})
$bb = Get-CimInstance Win32_BaseBoard | Select-Object -First 1
$bios = Get-CimInstance Win32_BIOS | Select-Object -First 1
$cs = Get-CimInstance Win32_ComputerSystem
$chassis = @(Get-CimInstance Win32_SystemEnclosure | ForEach-Object { $_.ChassisTypes })
$Rep.laptop = [bool](($cs.PCSystemType -eq 2) -or (@($chassis | Where-Object { $_ -in 8, 9, 10, 11, 12, 14, 30, 31, 32 }).Count -gt 0) -or (@(Get-CimInstance Win32_Battery).Count -gt 0))
$Rep.model = (S ("" + $cs.Manufacturer + " " + $cs.Model))
$Rep.board = [ordered]@{ maker = (S $bb.Manufacturer); model = (S $bb.Product); bios = (S $bios.SMBIOSBIOSVersion); bios_date = (D $bios.ReleaseDate); auto_pagefile = $cs.AutomaticManagedPagefile }
$Rep.power = Grab { (powercfg /getactivescheme) -join ' ' }
$Rep.fast_startup = Grab { (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power').HiberbootEnabled }
$Rep.reboot_pending = (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired') -or (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending')
$Rep.av = @(Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct | ForEach-Object { [ordered]@{ name = (S $_.displayName); state = $_.productState } })
$Rep.thermal = @(Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature | ForEach-Object { [math]::Round($_.CurrentTemperature / 10 - 273.15, 1) })

Step 'ram'
$Rep.ram = @(Get-CimInstance Win32_PhysicalMemory | ForEach-Object {
  [ordered]@{ cap = [int64]$_.Capacity; speed = $_.Speed; conf = $_.ConfiguredClockSpeed; slot = (S $_.DeviceLocator); bank = (S $_.BankLabel); maker = (S $_.Manufacturer); part = (S $_.PartNumber); type = $_.SMBIOSMemoryType }
})
$Rep.ram_slots = Grab { (Get-CimInstance Win32_PhysicalMemoryArray | Where-Object { $_.Use -eq 3 } | Measure-Object -Property MemoryDevices -Sum).Sum }
$Rep.pagefile = @(Get-CimInstance Win32_PageFileUsage | ForEach-Object { [ordered]@{ name = (S $_.Name); alloc_mb = $_.AllocatedBaseSize; peak_mb = $_.PeakUsage; cur_mb = $_.CurrentUsage } })

Step 'disks'
$sysLetter = $env:SystemDrive.TrimEnd(':')
$sysDisk = Grab { (Get-Partition -DriveLetter $sysLetter | Get-Disk).Number }
if ($null -eq $sysDisk) { $sysDisk = -1 }
$dd = @(Get-CimInstance Win32_DiskDrive)
$pd = @(Get-PhysicalDisk)
if ($pd.Count -gt 0) {
  $Rep.disks = @($pd | ForEach-Object {
    $p = $_; $id = [int]$p.DeviceId
    $rel = Grab { $p | Get-StorageReliabilityCounter }
    $letters = @(Grab { Get-Partition -DiskNumber $id | Where-Object { "$($_.DriveLetter)" -match '^[A-Za-z]$' } | ForEach-Object { "$($_.DriveLetter):" } })
    $w = $dd | Where-Object { $_.Index -eq $id } | Select-Object -First 1
    [ordered]@{ id = $id; name = (S $p.FriendlyName); media = (S $p.MediaType); bus = (S $p.BusType); size = [int64]$p.Size; health = (S $p.HealthStatus); op = (S $p.OperationalStatus); spindle = $p.SpindleSpeed; system = ($id -eq $sysDisk); letters = $letters; smart = (S $w.Status); temp = $rel.Temperature; temp_max = $rel.TemperatureMax; wear = $rel.Wear; read_err = $rel.ReadErrorsUncorrected; write_err = $rel.WriteErrorsUncorrected; hours = $rel.PowerOnHours }
  })
} else {
  $Rep.disks = @($dd | ForEach-Object { [ordered]@{ id = [int]$_.Index; name = (S $_.Model); media = ''; bus = (S $_.InterfaceType); size = [int64]$_.Size; health = ''; smart = (S $_.Status); system = ($_.Index -eq $sysDisk); letters = @() } })
}
$Rep.volumes = @(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | ForEach-Object { [ordered]@{ letter = (S $_.DeviceID); size = [int64]$_.Size; free = [int64]$_.FreeSpace; fs = (S $_.FileSystem); label = (S $_.VolumeName) } })
$Rep.system_drive = $env:SystemDrive

Step 'gpu'
$Rep.gpus = @(Get-CimInstance Win32_VideoController | ForEach-Object {
  [ordered]@{ name = (S $_.Name); driver = (S $_.DriverVersion); driver_date = (D $_.DriverDate); hres = $_.CurrentHorizontalResolution; vres = $_.CurrentVerticalResolution; hz = $_.CurrentRefreshRate; status = (S $_.Status); err = $_.ConfigManagerErrorCode }
})
$Rep.monitors = @(Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorListedSupportedSourceModes | ForEach-Object {
  $m = 0
  foreach ($s in $_.MonitorSourceModes) { if ($s.VerticalRefreshRateDenominator) { $hz = $s.VerticalRefreshRateNumerator / $s.VerticalRefreshRateDenominator; if ($hz -gt $m) { $m = $hz } } }
  [ordered]@{ inst = (S $_.InstanceName); max_hz = [math]::Round($m) }
})

Step 'devices'
$Rep.bad_devices = @(Get-CimInstance Win32_PnPEntity -Filter 'ConfigManagerErrorCode <> 0' | Select-Object -First 30 | ForEach-Object { [ordered]@{ name = (S $_.Name); code = $_.ConfigManagerErrorCode; cls = (S $_.PNPClass) } })

Step 'startup'
$dis = @{}
foreach ($k in 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run', 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run', 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run32', 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder', 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder') {
  $it = Get-Item $k
  if ($it) { foreach ($n in $it.GetValueNames()) { $v = $it.GetValue($n); if ($v -and ($v[0] -band 1)) { $dis[$n] = 1 } } }
}
$Rep.startup = @(Get-CimInstance Win32_StartupCommand | ForEach-Object {
  $n = S $_.Name
  [ordered]@{ name = $n; cmd = (S $_.Command); loc = (S $_.Location); off = ($dis.ContainsKey($n) -or $dis.ContainsKey("$n.lnk")) }
})

Step 'events'
$since = (Get-Date).AddDays(-14)
function Ev($h, $max) {
  @(Get-WinEvent -FilterHashtable $h -MaxEvents $max | ForEach-Object {
    $m = (S $_.Message); if ($m.Length -gt 400) { $m = $m.Substring(0, 400) }
    $app = ''; if ($_.Id -eq 1000 -or $_.Id -eq 1002) { try { $app = S $_.Properties[0].Value } catch {} }
    [ordered]@{ t = (D $_.TimeCreated); id = $_.Id; lvl = [int]$_.Level; src = (S $_.ProviderName); msg = $m; app = $app }
  })
}
$Rep.ev_crash = Ev @{ LogName = 'System'; Id = 41, 6008, 1001; StartTime = $since } 40
$Rep.ev_disk = Ev @{ LogName = 'System'; Id = 7, 11, 51, 55, 98, 129, 153, 157; StartTime = $since } 60
$Rep.ev_whea = Ev @{ LogName = 'System'; ProviderName = 'Microsoft-Windows-WHEA-Logger'; StartTime = $since } 30
$Rep.ev_gpu = Ev @{ LogName = 'System'; Id = 4101; StartTime = $since } 30
$Rep.ev_app = Ev @{ LogName = 'Application'; Id = 1000, 1002; StartTime = $since } 80
$Rep.boots = @(Get-WinEvent -FilterHashtable @{ LogName = 'Microsoft-Windows-Diagnostics-Performance/Operational'; Id = 100 } -MaxEvents 6 | ForEach-Object {
  $x = Xd $_; [ordered]@{ t = (D $_.TimeCreated); boot_ms = $x['BootTime']; main_ms = $x['MainPathBootTime']; post_ms = $x['BootPostBootTime'] }
})
$Rep.boot_slow = @(Get-WinEvent -FilterHashtable @{ LogName = 'Microsoft-Windows-Diagnostics-Performance/Operational'; Id = 101, 102, 103, 106, 109 } -MaxEvents 40 | ForEach-Object {
  $x = Xd $_; $n = $x['FriendlyName']; if (-not $n) { $n = $x['Name'] }
  [ordered]@{ t = (D $_.TimeCreated); id = $_.Id; name = (S $n); file = (S $x['Name']); total_ms = $x['TotalTime']; degr_ms = $x['DegradationTime'] }
})

$Rep.reached = 'end'
Save
Step 'end'
'''

# Compteurs que psutil ne donne pas : performance réelle du processeur (bridage) et charge du GPU.
COUNTERS_PS = r'''
$ErrorActionPreference = 'SilentlyContinue'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
while ($true) {
  $o = [ordered]@{ t = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() }
  $d = @{}
  foreach ($x in @(Get-CimInstance Win32_PerfFormattedData_PerfDisk_PhysicalDisk)) { if ($x.Name -ne '_Total') { $d['PhysicalDrive' + ($x.Name -split ' ')[0]] = 100 - [math]::Min(100, [double]$x.PercentIdleTime) } }
  if ($d.Count) { $o.disks = $d }
  $p = Get-CimInstance Win32_PerfFormattedData_Counters_ProcessorInformation -Filter "Name='_Total'"
  if ($p) { $o.perf = $p.PercentProcessorPerformance; $o.freq = $p.ProcessorFrequency }
  $g = @(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine -Filter "Name LIKE '%engtype_3D%'")
  if ($g.Count -gt 0) {
    $sum = @{}
    foreach ($e in $g) { $l = ($e.Name -split '_luid_')[1]; if ($l) { $l = ($l -split '_phys_')[0] } else { $l = 'x' }; $sum[$l] = [double]$sum[$l] + [double]$e.UtilizationPercentage }
    $o.gpu = [math]::Min(100, [math]::Round(($sum.Values | Measure-Object -Maximum).Maximum, 1))
  }
  [Console]::Out.WriteLine((ConvertTo-Json -InputObject $o -Compress)); [Console]::Out.Flush()
  Start-Sleep -Milliseconds 850
}
'''


def _ps_cmd(script_path, *args):
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    if not os.path.isfile(exe):
        exe = "powershell.exe"
    return [exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script_path, *args]


def _write_temp(text, suffix):
    fd, path = tempfile.mkstemp(prefix="tomap_", suffix=suffix)
    with os.fdopen(fd, "w", encoding="utf-8-sig") as f:  # BOM : PowerShell 5 lit alors bien les accents
        f.write(text)
    return path


def as_list(v):
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def is_admin():
    if not IS_WIN:
        return False
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _parse_time(s):
    if not s:
        return None
    try:
        s = re.sub(r"(\.\d{6})\d+", r"\1", s)  # .NET donne 7 décimales
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


# --------------------------------------------------------------------------- écrans
def displays():
    """Fréquence actuelle et maximale de chaque écran, à sa définition actuelle."""
    if not IS_WIN:
        return []
    import ctypes
    from ctypes import wintypes

    class DISPLAY_DEVICE(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("DeviceName", wintypes.WCHAR * 32), ("DeviceString", wintypes.WCHAR * 128),
                    ("StateFlags", wintypes.DWORD), ("DeviceID", wintypes.WCHAR * 128), ("DeviceKey", wintypes.WCHAR * 128)]

    class DEVMODE(ctypes.Structure):
        _fields_ = [("dmDeviceName", wintypes.WCHAR * 32), ("dmSpecVersion", wintypes.WORD), ("dmDriverVersion", wintypes.WORD),
                    ("dmSize", wintypes.WORD), ("dmDriverExtra", wintypes.WORD), ("dmFields", wintypes.DWORD), ("pos", ctypes.c_long * 2),
                    ("dmDisplayOrientation", wintypes.DWORD), ("dmDisplayFixedOutput", wintypes.DWORD), ("color", ctypes.c_short * 5),
                    ("dmFormName", wintypes.WCHAR * 32), ("dmLogPixels", wintypes.WORD), ("dmBitsPerPel", wintypes.DWORD),
                    ("dmPelsWidth", wintypes.DWORD), ("dmPelsHeight", wintypes.DWORD), ("dmDisplayFlags", wintypes.DWORD),
                    ("dmDisplayFrequency", wintypes.DWORD), ("rest", wintypes.DWORD * 8)]
    u = ctypes.windll.user32
    out, i = [], 0
    while True:
        a = DISPLAY_DEVICE(cb=ctypes.sizeof(DISPLAY_DEVICE))
        if not u.EnumDisplayDevicesW(None, i, ctypes.byref(a), 0):
            break
        i += 1
        if not a.StateFlags & 1:          # pas relié au bureau
            continue
        m = DISPLAY_DEVICE(cb=ctypes.sizeof(DISPLAY_DEVICE))
        u.EnumDisplayDevicesW(a.DeviceName, 0, ctypes.byref(m), 0)
        cur = DEVMODE(dmSize=ctypes.sizeof(DEVMODE))
        if not u.EnumDisplaySettingsW(a.DeviceName, -1, ctypes.byref(cur)):
            continue
        best, j = cur.dmDisplayFrequency, 0
        while True:
            md = DEVMODE(dmSize=ctypes.sizeof(DEVMODE))
            if not u.EnumDisplaySettingsW(a.DeviceName, j, ctypes.byref(md)):
                break
            j += 1
            if (md.dmPelsWidth, md.dmPelsHeight) == (cur.dmPelsWidth, cur.dmPelsHeight):
                best = max(best, md.dmDisplayFrequency)
        out.append({"name": m.DeviceString or "Écran %d" % (len(out) + 1), "gpu": a.DeviceString, "w": cur.dmPelsWidth, "h": cur.dmPelsHeight,
                    "hz": cur.dmDisplayFrequency, "max_hz": best, "primary": bool(a.StateFlags & 4)})
    return out


# --------------------------------------------------------------------------- données « en ce moment »
def live_snapshot():
    out = {"procs": [], "cpu": None, "ram": None}
    if not psutil:
        return out
    try:
        procs = list(psutil.process_iter(["name", "memory_info"]))
        for p in procs:
            try:
                p.cpu_percent(None)
            except Exception:
                pass
        out["cpu"] = psutil.cpu_percent(interval=1.0)
        ncpu = psutil.cpu_count() or 1
        by = defaultdict(lambda: {"ram": 0, "cpu": 0.0, "n": 0})
        for p in procs:
            try:
                nm = p.info["name"] or "?"
                if p.pid == 0 or nm.lower() in ("system idle process", "idle"):
                    continue
                g = by[nm]
                g["ram"] += p.info["memory_info"].rss if p.info["memory_info"] else 0
                g["cpu"] += p.cpu_percent(None) / ncpu
                g["n"] += 1
            except Exception:
                pass
        out["procs"] = sorted(({"name": k, **v} for k, v in by.items()), key=lambda x: -x["ram"])[:15]
        out["procs_cpu"] = sorted(({"name": k, **v} for k, v in by.items()), key=lambda x: -x["cpu"])[:8]
        vm = psutil.virtual_memory()
        out["ram"] = {"total": vm.total, "used": vm.total - vm.available, "percent": vm.percent}
        out["nprocs"] = len(procs)
        out["boot"] = psutil.boot_time()
        out["ncpu"] = ncpu
    except Exception:
        pass
    return out


def _fallback_snapshot():
    """Hors Windows (développement) : de quoi afficher l'onglet."""
    import platform
    d = {"admin": False, "os": {"caption": platform.system() + " " + platform.release(), "version": platform.version(), "build": ""},
         "cpu": [{"name": platform.processor() or platform.machine(), "cores": psutil.cpu_count(False) if psutil else None,
                  "threads": psutil.cpu_count() if psutil else None, "max_mhz": None}],
         "ram": [], "disks": [], "volumes": [], "gpus": [], "startup": [], "bad_devices": []}
    if psutil:
        vm = psutil.virtual_memory()
        d["os"]["ram_total_kb"] = vm.total // 1024
        d["os"]["boot"] = datetime.fromtimestamp(psutil.boot_time(), timezone.utc).isoformat()
        for part in psutil.disk_partitions():
            try:
                u = psutil.disk_usage(part.mountpoint)
                d["volumes"].append({"letter": part.mountpoint, "size": u.total, "free": u.free, "fs": part.fstype})
            except Exception:
                pass
    return d


class CheckupJob:
    def __init__(self):
        self.state = "idle"
        self.step = None
        self.started = None
        self.finished = None
        self.data = None
        self.findings = None
        self.previous = None
        self.error = None

    def start(self):
        self.state = "running"
        self.started = time.time()
        threading.Thread(target=self._run, daemon=True).start()

    def progress(self):
        return {"state": self.state, "step": self.step, "elapsed": time.time() - (self.started or time.time()),
                "steps": [{"key": k, "label": l} for k, l in STEPS], "error": self.error}

    def _run(self):
        try:
            fake = os.environ.get("TOMAP_FAKE_CHECKUP")
            if fake:
                for k, _ in STEPS[:-1]:
                    self.step = k
                    time.sleep(0.35)
                with open(fake, encoding="utf-8") as f:
                    data = json.load(f)
            elif IS_WIN:
                data = self._collect_windows()
            else:
                self.step = "sys"
                data = _fallback_snapshot()
            self.step = "live"
            if "displays" not in data:
                try:
                    data["displays"] = displays()
                except Exception:
                    data["displays"] = []
            data["live"] = live_snapshot()
            data["time"] = time.time()
            self.data = data
            self.findings = analyze(data)
            self.previous = compare_with_last(data, self.findings)
            self.state = "done"
        except Exception as exc:
            self.error = str(exc)
            self.state = "error"
        self.finished = time.time()

    def _collect_windows(self):
        script = _write_temp(SNAPSHOT_PS, ".ps1")
        fd, outp = tempfile.mkstemp(prefix="tomap_", suffix=".json")
        os.close(fd)
        try:
            proc = subprocess.Popen(_ps_cmd(script, outp), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
            self.timed_out = False

            def watchdog():
                if proc.poll() is None:
                    self.timed_out = True
                    try:
                        proc.kill()
                    except Exception:
                        pass
            dog = threading.Timer(240, watchdog)
            dog.daemon = True
            dog.start()
            for raw in iter(proc.stdout.readline, b""):
                line = raw.decode("utf-8", "replace").strip()
                if line.startswith("STEP:"):
                    self.step = line[5:].strip()
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
            dog.cancel()
            with open(outp, encoding="utf-8-sig") as f:
                txt = f.read().strip()
            if not txt:
                raise RuntimeError("Windows n'a renvoyé aucune information en 4 minutes (PowerShell ou WMI bloqué)")
            data = json.loads(txt)
            if isinstance(data, dict) and data.get("reached") != "end":
                data["incomplete"] = self.step or "sys"
            if not isinstance(data, dict):
                raise RuntimeError("réponse inattendue de Windows (%s)" % txt[:60])
            return data
        finally:
            for p in (script, outp):
                try:
                    os.remove(p)
                except OSError:
                    pass

    def result(self):
        if self.state != "done":
            return {"state": self.state}
        return {"state": "done", "data": self.data, "findings": self.findings, "score": score(self.findings), "previous": self.previous,
                "duration": (self.finished or time.time()) - self.started}


# --------------------------------------------------------------------------- suivi d'un check-up à l'autre
def compare_with_last(data, findings):
    """Garde le résultat et le compare au précédent : ce qui est réglé, ce qui est nouveau."""
    import paths
    p = os.path.join(paths.app_dir(), "check-ups.json")
    try:
        with open(p, encoding="utf-8") as f:
            log = json.load(f)
    except (OSError, ValueError):
        log = []
    now = {"time": data.get("time"), "score": score(findings), "admin": bool(data.get("admin")),
           "issues": {f["key"] or f["title"]: f["title"] for f in findings if f["sev"] in ("bad", "warn")}}
    prev = log[-1] if log else None
    try:
        paths.write_atomic(p, json.dumps((log + [now])[-60:], ensure_ascii=False).encode("utf-8"))
    except OSError:
        pass
    if not prev:
        return None
    return {"time": prev["time"], "score": prev["score"],
            "fixed": [t for k, t in prev["issues"].items() if k not in now["issues"]],
            "new": [t for k, t in now["issues"].items() if k not in prev["issues"]]}


# --------------------------------------------------------------------------- analyse
GB = 1024 ** 3
DISCRETE = re.compile(r"nvidia|geforce|\brtx\b|\bgtx\b|quadro|radeon\s+(rx|pro|r9|r7|vii)|\barc\s*[ab]\d", re.I)
INTEGRATED = re.compile(r"intel.*(uhd|hd graphics|iris)|radeon\(tm\)\s*graphics|radeon graphics|vega \d+ graphics|radeon\(tm\) \d+m", re.I)
BASIC = re.compile(r"basic display|affichage de base|carte graphique de base|base microsoft", re.I)
HEAVY_AV = re.compile(r"mcafee|norton|avast|avg|kaspersky|bitdefender|eset|avira|total ?av|panda|webroot|360", re.I)
POWER = {
    "a1841308-3545-4fab-bc81-f27d6e6a6b46": ("Économie d'énergie", "saver"),
    "381b4222-f694-41f0-9685-ff5bb260df2e": ("Utilisation normale", "balanced"),
    "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c": ("Performances élevées", "high"),
    "e9a42b02-d5df-448d-aa00-03f14749eb61": ("Performances optimales", "ultimate"),
}


# Réglage de Windows à ouvrir pour chaque constat : (cible de server.OPEN_TARGETS, texte du bouton)
SETTINGS = {
    "sys_full": ("storage", "Ouvrir le stockage"), "ram_full": ("taskmgr", "Gestionnaire des tâches"), "pagefile": ("performance", "Options de performances"),
    "power_saver": ("power", "Ouvrir l'alimentation"), "hz": ("display", "Ouvrir l'affichage"), "drivers": ("devices", "Gestionnaire de périphériques"),
    "startup_many": ("startup", "Applis de démarrage"), "startup_some": ("startup", "Applis de démarrage"), "boot_slow": ("startup", "Applis de démarrage"),
    "reboot": ("update", "Windows Update"), "av_multi": ("apps", "Applis installées"), "av_heavy": ("apps", "Applis installées"), "app_crash": ("apps", "Applis installées"),
    "rec_cpu": ("taskmgr", "Gestionnaire des tâches"), "rec_ram": ("taskmgr", "Gestionnaire des tâches"),
}


def F(sev, area, title, detail, fix=None, key=None):
    o = SETTINGS.get(key)
    return {"sev": sev, "area": area, "title": title, "detail": detail, "fix": fix, "key": key, "open": o[0] if o else None, "open_label": o[1] if o else None}


def fmt(b):
    if b is None:
        return "—"
    units = ["o", "Ko", "Mo", "Go", "To"]
    v, i = float(abs(b)), 0
    while v >= 1024 and i < len(units) - 1:
        v /= 1024
        i += 1
    s = ("%.0f" if i == 0 or v >= 100 else "%.1f" if v >= 10 else "%.2f") % v
    return s.replace(".", ",") + " " + units[i]


def ram_speed(stick):
    v = stick.get("conf") or stick.get("speed") or 0
    try:
        v = int(v)
    except (TypeError, ValueError):
        return 0
    t = stick.get("type")
    if t == 26 and 0 < v < 1600:   # certains PC donnent des MHz au lieu de MT/s
        v *= 2
    if t == 34 and 0 < v < 3200:
        v *= 2
    return v


def ram_rated(stick):
    """Vitesse annoncée par la référence de la barrette (ex. F4-3200C16 → 3200)."""
    part = stick.get("part") or ""
    best = 0
    for m in re.finditer(r"(?<!\d)(2[4-9]\d\d|[3-8]\d\d\d)(?!\d)", part):
        n = int(m.group(1))
        if n % 100 in (0, 33, 66, 67) or n in (2666, 3466, 3733, 4266):
            best = max(best, n)
    return best


def ram_channel(stick):
    s = (stick.get("slot", "") + " " + stick.get("bank", "")).upper()
    for pat in (r"CHANNEL\s*([A-H])", r"DIMM[_\s-]?([A-H])\d", r"\b([A-H])\d\b", r"CHANNEL([A-H])"):
        m = re.search(pat, s)
        if m:
            return m.group(1)
    return None


def disk_kind(d):
    media = (d.get("media") or "").upper()
    if media == "SSD" or (d.get("bus") or "").upper() == "NVME":
        return "SSD"
    if media == "HDD" or (d.get("spindle") or 0) > 0:
        return "HDD"
    return "?"


def disk_errors(d):
    """Vraies erreurs de disque. Windows écrit aussi dans ce journal des messages rassurants (« le volume est sain »,
    événement 98) et le retrait d'une clé USB (157) : ils ne comptent pas."""
    return [e for e in as_list(d.get("ev_disk"))
            if re.search(r"disk|stor|ahci|nvme|iastor|ntfs|volmgr|partmgr", e.get("src") or "", re.I)
            and e.get("id") not in (98, 157) and (e.get("lvl") or 2) <= 3]


def blue_screens(d):
    """L'événement 1001 sert aussi à d'autres composants (réseau…) : seul le rapport d'erreur système est un écran bleu."""
    return [e for e in as_list(d.get("ev_crash")) if e.get("id") == 1001 and re.search(r"WER-SystemErrorReporting|BugCheck", e.get("src") or "", re.I)]


def hard_stops(d):
    """Arrêts brutaux : Windows en note souvent deux traces (41 et 6008) pour un seul arrêt."""
    out, last = [], None
    evs = [(e, _parse_time(e.get("t")) or 0) for e in as_list(d.get("ev_crash")) if e.get("id") in (41, 6008)]
    for e, t in sorted(evs, key=lambda x: -x[1]):
        if last is None or abs(last - t) > 600 or not t:
            out.append(e)
            last = t
    return out


def analyze(d):
    out = []
    add = out.append
    admin = bool(d.get("admin"))
    disks = as_list(d.get("disks"))
    vols = as_list(d.get("volumes"))
    sticks = as_list(d.get("ram"))
    gpus = as_list(d.get("gpus"))
    live = d.get("live") or {}
    now = d.get("time") or time.time()
    laptop = bool(d.get("laptop"))

    # ---- disque système
    sysd = next((x for x in disks if x.get("system")), None)
    if sysd:
        k = disk_kind(sysd)
        if k == "HDD":
            add(F("bad", "Démarrage", "Windows est installé sur un disque dur classique",
                  "« %s » est un disque mécanique. Il est 50 à 100 fois plus lent qu'un SSD pour les petites lectures : démarrage de plusieurs minutes, ouvertures lentes et saccades dès que Windows ou un jeu charge des fichiers." % sysd.get("name", "?"),
                  "Installe Windows sur un SSD (un NVMe de 500 Go coûte autour de 40 €) et garde le disque dur pour les fichiers.", "sys_hdd"))
        elif k == "SSD":
            add(F("good", "Disque", "Windows est sur un SSD", "%s (%s)." % (sysd.get("name", "?"), sysd.get("bus") or "SSD"), key="sys_ssd"))
    for x in disks:
        bad = []
        if x.get("health") and x["health"].lower() not in ("healthy", "sain", ""):
            bad.append("état Windows : %s" % x["health"])
        if (x.get("smart") or "").lower() in ("pred fail", "error", "degraded"):
            bad.append("SMART : %s" % x["smart"])
        if (x.get("wear") or 0) >= 80:
            bad.append("usure %s %%" % x["wear"])
        if (x.get("read_err") or 0) > 0 or (x.get("write_err") or 0) > 0:
            bad.append("%s erreurs de lecture/écriture non corrigées" % ((x.get("read_err") or 0) + (x.get("write_err") or 0)))
        if bad:
            add(F("bad", "Disque", "Le disque « %s » montre des signes de faiblesse" % x.get("name", "?"), " · ".join(bad) + ".",
                  "Sauvegarde ce qui compte dessus dès maintenant, puis prévois de le remplacer.", "disk_health"))
        if (x.get("temp") or 0) >= 65:
            add(F("warn", "Disque", "Le disque « %s » chauffe (%s °C)" % (x.get("name", "?"), x["temp"]),
                  "Au-delà de 65-70 °C un SSD ralentit pour se protéger.", "Vérifie le flux d'air du boîtier ou ajoute un dissipateur au NVMe.", "disk_temp"))

    evd = disk_errors(d)
    if evd:
        srcs = sorted({e.get("src") or "?" for e in evd})
        add(F("bad" if len(evd) >= 3 else "warn", "Disque", "%d erreur%s de disque dans les journaux (14 jours)" % (len(evd), "s" if len(evd) > 1 else ""),
              "Windows a signalé des blocs illisibles ou des disques qui ne répondaient plus (%s). Ça provoque exactement des gels de quelques secondes." % ", ".join(srcs),
              "Rebranche ou change le câble SATA (et sa prise d'alimentation), puis surveille si les erreurs reviennent. Si oui, le disque est en fin de vie.", "disk_events"))

    sysletter = (d.get("system_drive") or "C:").upper()
    for v in vols:
        if not v.get("size"):
            continue
        free_p = 100.0 * v["free"] / v["size"]
        if v.get("letter", "").upper() == sysletter and (free_p < 10 or v["free"] < 15 * GB):
            add(F("bad" if free_p < 5 or v["free"] < 6 * GB else "warn", "Disque", "Le disque système est presque plein",
                  "Plus que %s libres sur %s (%.0f %%). Windows a besoin de place pour la mémoire virtuelle et les mises à jour." % (fmt(v["free"]), fmt(v["size"]), free_p),
                  "Libère au moins 15-20 % : lance une analyse dans Tomap pour voir où part la place.", "sys_full"))

    # ---- mémoire
    total_kb = (d.get("os") or {}).get("ram_total_kb") or 0
    total = sum(int(s.get("cap") or 0) for s in sticks) or total_kb * 1024
    if total:
        g = total / GB
        if g < 7.5:
            add(F("bad", "Mémoire", "Seulement %.0f Go de mémoire vive" % g, "Windows et un navigateur en prennent déjà 5-6 Go : le PC passe son temps à utiliser le disque à la place.", "Passe à 16 Go (2 × 8 Go).", "ram_low"))
        elif g < 15:
            add(F("warn", "Mémoire", "%.0f Go de mémoire vive : c'est juste pour jouer" % g, "Les jeux récents + Discord + navigateur dépassent souvent 8 Go, ce qui cause des saccades.", "16 Go (2 × 8 Go) est le minimum confortable.", "ram_mid"))
    if sticks:
        n = len(sticks)
        chans = [ram_channel(s) for s in sticks]
        if n == 1:
            add(F("warn", "Mémoire", "Une seule barrette de RAM : simple canal",
                  "Avec une seule barrette, le processeur n'a qu'un chemin vers la mémoire. Dans les jeux ça coûte souvent 10 à 30 % de FPS et des micro-saccades.",
                  "Ajoute une 2e barrette identique (ou passe à un kit de 2).", "ram_single"))
        elif n == 2 and all(chans) and chans[0] == chans[1]:
            add(F("warn", "Mémoire", "Les 2 barrettes semblent sur le même canal",
                  "Emplacements détectés : %s. Sur la plupart des cartes mères il faut les mettre en A2 et B2 (2e et 4e slot en partant du processeur) pour le double canal." % ", ".join(s.get("slot") or "?" for s in sticks),
                  "Vérifie dans le manuel de la carte mère quels slots utiliser avec 2 barrettes.", "ram_samechan"))
        elif n >= 2:
            add(F("good", "Mémoire", "%d barrettes : double canal probable" % n, "Emplacements : %s." % ", ".join(s.get("slot") or "?" for s in sticks), key="ram_dual"))
        sp = ram_speed(sticks[0])
        rated = max(ram_rated(s) for s in sticks)
        t = sticks[0].get("type")
        ddr = "DDR5" if t == 34 else "DDR4" if t == 26 else "DDR"
        base = 4800 if t == 34 else 2666 if t == 26 else 0
        if sp and rated and rated - sp < 200 and base and sp <= base:
            add(F("info", "Mémoire", "RAM d'entrée de gamme (%d MT/s)" % sp,
                  "Les barrettes sont conçues pour %d MT/s : il n'y a pas de profil XMP à activer. Pour un processeur récent, c'est une mémoire lente qui coûte quelques FPS, sans être une cause de gros ralentissements." % rated,
                  "Si un jour tu veux gagner un peu en jeu : un kit 2 × 16 Go %s à 3200 ou 3600 MT/s." % ddr, "ram_slow"))
        elif not laptop and sp and ((rated and rated - sp >= 200) or (base and sp <= base and not rated)):   # pas de réglage XMP sur un portable
            msg = "La RAM tourne à %d MT/s" % sp + (" alors que les barrettes sont prévues pour %d MT/s." % rated if rated > sp else ", la vitesse de base en %s." % ddr)
            add(F("warn", "Mémoire", "Profil XMP / EXPO probablement pas activé",
                  msg + " C'est un oubli très fréquent sur un PC monté soi-même : la mémoire reste en mode lent par défaut.",
                  "Dans le BIOS, active XMP (Intel) ou EXPO / DOCP (AMD), profil 1. Si le PC devient instable ensuite, désactive-le.", "ram_xmp"))
        parts = {(s.get("part") or "").strip() for s in sticks}
        caps = {s.get("cap") for s in sticks}
        if len(parts) > 1 or len(caps) > 1:
            add(F("info", "Mémoire", "Barrettes de modèles différents", "Références : %s. Mélanger des kits peut rendre la mémoire instable ou la brider." % " / ".join(sorted(p or "?" for p in parts)),
                  "Si tu as des écrans bleus, teste avec un seul modèle de barrettes.", "ram_mixed"))
    ramlive = live.get("ram") or {}
    if ramlive.get("percent", 0) >= 85:
        top = ", ".join("%s (%s)" % (p["name"], fmt(p["ram"])) for p in (live.get("procs") or [])[:4])
        add(F("warn", "Mémoire", "Mémoire presque pleine en ce moment (%.0f %%)" % ramlive["percent"], "Les plus gourmands : %s." % top,
              "Ferme ce qui ne sert pas, ou ajoute de la RAM si ça arrive souvent.", "ram_full"))
    pf = as_list(d.get("pagefile"))
    if d.get("pagefile") is not None and not pf and total and total < 16.5 * GB:
        add(F("warn", "Mémoire", "Pas de fichier d'échange", "Avec moins de 16 Go, sans mémoire virtuelle les programmes plantent ou gèlent quand la RAM est pleine.",
              "Paramètres › Système › Informations système › Paramètres avancés › Performances › Mémoire virtuelle : « Gestion automatique ».", "pagefile"))

    # ---- processeur / énergie
    pw = (d.get("power") or "").lower()
    plan = next((v for k, v in POWER.items() if k in pw), None)
    if plan and plan[1] == "saver":
        add(F("warn", "Processeur", "Mode « Économie d'énergie » activé", "Windows bride volontairement le processeur dans ce mode.",
              "Paramètres › Système › Alimentation : choisis « Performances équilibrées » ou « Meilleures performances ».", "power_saver"))
    temps = [t for t in as_list(d.get("thermal")) if isinstance(t, (int, float)) and 0 < t < 130]
    if temps and max(temps) >= 90:
        add(F("warn", "Processeur", "Température élevée signalée par la carte mère (%.0f °C)" % max(temps), "Cette sonde n'est pas toujours fiable, mais si elle dit vrai, le processeur ralentit pour ne pas griller.",
              "Vérifie la vraie température avec HWiNFO. Si elle dépasse 90 °C : ventilateurs encrassés, ventirad mal fixé ou pâte thermique à refaire.", "temp_high"))

    # ---- carte graphique
    disc = [x for x in gpus if DISCRETE.search(x.get("name", ""))]
    integ = [x for x in gpus if INTEGRATED.search(x.get("name", ""))]
    basic = [x for x in gpus if BASIC.search(x.get("name", ""))]
    if basic:
        add(F("bad", "Graphismes", "Aucun pilote graphique installé", "Windows utilise « %s » : pas d'accélération, tout rame et les jeux saccadent." % basic[0]["name"],
              "Installe le pilote de ta carte graphique depuis le site NVIDIA, AMD ou Intel.", "gpu_basic"))
    on = lambda x: (x.get("hres") or 0) > 0
    if not laptop and disc and integ and not any(on(x) for x in disc) and any(on(x) for x in integ):
        add(F("bad", "Graphismes", "L'écran semble branché sur la carte mère",
              "L'affichage passe par « %s » (le processeur) au lieu de « %s ». La carte graphique ne sert alors presque à rien." % (integ[0]["name"], disc[0]["name"]),
              "Branche le câble de l'écran sur les prises de la carte graphique (en bas du boîtier, à l'horizontale), pas sur celles près des ports USB.", "gpu_mobo"))
    for x in disc or [g for g in gpus if not BASIC.search(g.get("name", ""))]:
        t = _parse_time(x.get("driver_date"))
        if t and now - t > 400 * 86400:
            add(F("warn", "Graphismes", "Pilote graphique ancien", "Pilote de « %s » daté du %s." % (x["name"], datetime.fromtimestamp(t).strftime("%d/%m/%Y")),
                  "Mets-le à jour (GeForce Experience / NVIDIA App, AMD Adrenalin ou Intel).", "gpu_old"))
            break
    scr = as_list(d.get("displays"))
    if not scr:      # ancienne méthode, moins précise
        scr = [{"name": "", "hz": max([g.get("hz") or 0 for g in gpus] or [0]), "max_hz": max([m.get("max_hz") or 0 for m in as_list(d.get("monitors"))] or [0])}]
    slow = [x for x in scr if (x.get("max_hz") or 0) >= 75 and 0 < (x.get("hz") or 0) <= x["max_hz"] - 14]
    for x in slow:
        nm = x.get("name") or ""
        nm = "" if re.search(r"generic|générique|pnp", nm, re.I) else nm
        add(F("warn", "Graphismes", "L'écran%s tourne à %d Hz au lieu de %d Hz" % (" « %s »" % nm if nm else "", x["hz"], x["max_hz"]), "L'image paraît saccadée même quand le jeu tourne bien.",
              "Dans l'affichage avancé, choisis cet écran puis la fréquence d'actualisation la plus haute. Utilise un câble DisplayPort si possible.", "hz"))

    # ---- pilotes
    bad_dev = [x for x in as_list(d.get("bad_devices")) if x.get("code") not in (22, 45)]
    if bad_dev:
        names = ", ".join(x.get("name") or "?" for x in bad_dev[:5])
        add(F("warn", "Pilotes", "%d périphérique%s sans pilote ou en erreur" % (len(bad_dev), "s" if len(bad_dev) > 1 else ""), "%s." % names,
              "Installe les pilotes « chipset » depuis le site de ta carte mère (page Support / Téléchargements de ton modèle exact).", "drivers"))

    # ---- démarrage
    st = [x for x in as_list(d.get("startup")) if not x.get("off")]
    if len(st) >= 12:
        add(F("warn", "Démarrage", "%d programmes se lancent au démarrage" % len(st), "Chacun ralentit l'arrivée sur le bureau et occupe de la mémoire en arrière-plan.",
              "Gestionnaire des tâches (Ctrl+Maj+Échap) › Applications de démarrage : désactive tout ce qui n'est pas indispensable.", "startup_many"))
    elif len(st) >= 7:
        add(F("info", "Démarrage", "%d programmes se lancent au démarrage" % len(st), "C'est un peu chargé.", "Fais le tri dans le Gestionnaire des tâches › Applications de démarrage.", "startup_some"))
    boots = [b for b in as_list(d.get("boots")) if b.get("boot_ms")]
    if boots:
        ms = int(boots[0]["boot_ms"])
        if ms >= 90000:
            add(F("bad" if ms >= 150000 else "warn", "Démarrage", "Dernier démarrage : %d s" % (ms // 1000),
                  "Un PC avec SSD devrait être prêt en 20-40 s.", "Regarde plus bas les programmes qui ralentissent le démarrage.", "boot_slow"))
    if d.get("fast_startup") == 1 and live.get("boot") and now - live["boot"] > 5 * 86400:
        add(F("info", "Démarrage", "Le PC n'a pas vraiment redémarré depuis %d jours" % ((now - live["boot"]) // 86400),
              "Avec le « démarrage rapide », « Arrêter » ne vide pas vraiment la mémoire : les soucis s'accumulent.", "Fais « Redémarrer » (pas Arrêter) de temps en temps.", "uptime"))

    # ---- stabilité
    bsod = blue_screens(d)
    kp = hard_stops(d)
    if bsod:
        add(F("bad", "Stabilité", "%d écran%s bleu%s en 14 jours" % (len(bsod), "s" if len(bsod) > 1 else "", "s" if len(bsod) > 1 else ""), _first_msg(bsod),
              "Souvent : RAM instable (XMP trop agressif, barrettes mélangées), pilote ou alimentation.", "bsod"))
    if kp:
        add(F("warn", "Stabilité", "%d arrêt%s brutal%s du PC" % (len(kp), "s" if len(kp) > 1 else "", "s" if len(kp) > 1 else ""),
              "Le PC s'est éteint ou a redémarré sans passer par « Arrêter » (coupure, gel complet, bouton maintenu).",
              "Si ça arrive en jeu : alimentation trop juste ou surchauffe.", "kpower"))
    whea = as_list(d.get("ev_whea"))
    if whea:
        add(F("bad", "Stabilité", "%d erreur%s matérielle%s (WHEA)" % (len(whea), "s" if len(whea) > 1 else "", "s" if len(whea) > 1 else ""),
              "Le processeur a signalé des erreurs matérielles. " + _first_msg(whea),
              "Désactive tout overclocking (et XMP pour tester), vérifie que la carte graphique est bien enfoncée et mets le BIOS à jour.", "whea"))
    tdr = as_list(d.get("ev_gpu"))
    if tdr:
        add(F("warn", "Graphismes", "Le pilote graphique a planté %d fois" % len(tdr), "Écran noir quelques secondes puis retour : le pilote a été relancé par Windows.",
              "Réinstalle proprement le pilote (DDU puis dernière version) et vérifie que les câbles d'alimentation PCIe sont bien branchés.", "tdr"))
    apps = defaultdict(int)
    for e in as_list(d.get("ev_app")):
        if e.get("app"):
            apps[e["app"]] += 1
    worst = sorted(apps.items(), key=lambda x: -x[1])[:5]
    if worst and worst[0][1] >= 3:
        add(F("info", "Stabilité", "Applications qui plantent ou gèlent souvent", ", ".join("%s (%d×)" % w for w in worst) + ".", "Mets-les à jour ou réinstalle-les.", "app_crash"))

    # ---- sécurité / logiciels
    av_on = [a for a in as_list(d.get("av")) if ((a.get("state") or 0) >> 12) & 0xF == 1]
    third = [a for a in av_on if "defender" not in a.get("name", "").lower()]
    if len(av_on) >= 2:
        add(F("warn", "Logiciels", "Plusieurs antivirus actifs en même temps", ", ".join(a["name"] for a in av_on) + " : ils analysent chaque fichier deux fois.",
              "Garde Windows Defender seul (il suffit) et désinstalle les autres.", "av_multi"))
    elif third and HEAVY_AV.search(third[0]["name"]):
        add(F("info", "Logiciels", "Antivirus tiers : %s" % third[0]["name"], "Ces suites sont souvent lourdes au démarrage.", "Windows Defender suffit pour la plupart des gens.", "av_heavy"))
    if d.get("reboot_pending"):
        add(F("info", "Système", "Un redémarrage est en attente", "Des mises à jour attendent d'être terminées.", "Redémarre le PC.", "reboot"))

    if d.get("incomplete"):
        lbl = dict(STEPS).get(d["incomplete"], d["incomplete"])
        add(F("warn", "Check-up", "Check-up incomplet : Windows a bloqué à l'étape « %s »" % lbl,
              "La collecte a dû être arrêtée au bout de 4 minutes. Un Windows qui met autant de temps à répondre à de simples questions est lui-même le signe d'un gros souci (disque saturé ou défaillant, service WMI abîmé).",
              "Lance l'enregistrement en direct pendant 3 minutes pour voir ce qui sature, puis exporte le rapport.", "incomplete"))
    if not admin and IS_WIN:
        add(F("info", "Check-up", "Check-up partiel (sans droits administrateur)",
              "Sans les droits admin, Windows cache la santé détaillée des disques, la durée de démarrage et certaines températures.",
              "Clique sur « Relancer en administrateur » pour un check-up complet.", "not_admin"))

    order = {"bad": 0, "warn": 1, "info": 2, "good": 3}
    out.sort(key=lambda f: order[f["sev"]])
    return out


def _first_msg(evs):
    m = (evs[0].get("msg") or "").split("\n")[0].strip()
    return (m[:220] + "…") if len(m) > 220 else m


def score(findings):
    s = 100
    for f in findings or []:
        s -= {"bad": 16, "warn": 6}.get(f["sev"], 0)
    return max(5, s)


# --------------------------------------------------------------------------- enregistrement en direct
class Recorder:
    def __init__(self, seconds, disk_names=None):
        self.seconds = max(15, min(int(seconds), 1800))
        self.disk_names = disk_names or {}
        self.samples = []
        self.state = "running"
        self.started = time.time()
        self.stop_flag = False
        self.counters = {}
        self.ps = None
        self.error = None
        self.proc_stats = defaultdict(lambda: {"cpu_sum": 0.0, "cpu_max": 0.0, "io": 0, "ram_max": 0, "seen": 0})

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self.stop_flag = True

    def _counters_reader(self):
        script = _write_temp(COUNTERS_PS, ".ps1")
        try:
            self.ps = subprocess.Popen(_ps_cmd(script), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                       stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
            for raw in iter(self.ps.stdout.readline, b""):
                if self.stop_flag:
                    break
                try:
                    self.counters = json.loads(raw.decode("utf-8", "replace"))
                    self.counters["_at"] = time.time()
                except ValueError:
                    pass
        except Exception:
            pass
        finally:
            try:
                os.remove(script)
            except OSError:
                pass

    def _run(self):
        if not psutil:
            self.error = "psutil manquant"
            self.state = "error"
            return
        if IS_WIN:
            threading.Thread(target=self._counters_reader, daemon=True).start()
        ncpu = psutil.cpu_count() or 1
        procs = {}
        psutil.cpu_percent(None)
        last_disk = psutil.disk_io_counters(perdisk=True) or {}
        last_t = time.time()
        try:
            while not self.stop_flag and time.time() - self.started < self.seconds:
                time.sleep(max(0.05, 1.0 - (time.time() - last_t)))
                now = time.time()
                dt = max(0.2, now - last_t)
                last_t = now
                s = {"t": round(now - self.started, 1), "cpu": psutil.cpu_percent(None)}
                vm = psutil.virtual_memory()
                s["ram"] = vm.percent
                # disques
                cur = psutil.disk_io_counters(perdisk=True) or {}
                disks = {}
                for name, c in cur.items():
                    p = last_disk.get(name)
                    if not p:
                        continue
                    ops = (c.read_count - p.read_count) + (c.write_count - p.write_count)
                    busy_ms = (c.read_time - p.read_time) + (c.write_time - p.write_time)
                    byts = (c.read_bytes - p.read_bytes) + (c.write_bytes - p.write_bytes)
                    disks[name] = {"busy": round(min(100.0, busy_ms / (dt * 10.0)), 1),
                                   "lat": round(busy_ms / ops, 1) if ops else 0.0,
                                   "mbs": round(byts / dt / 1048576, 2), "ops": int(ops / dt)}
                last_disk = cur
                # psutil additionne des attentes qui se chevauchent (un SSD paraît vite « à 100 % ») :
                # quand Windows donne le vrai temps d'inactivité, c'est lui qui fait foi.
                real = self.counters.get("disks") if now - self.counters.get("_at", 0) < 4 else None
                for name, v in (real or {}).items():
                    if name in disks and isinstance(v, (int, float)):
                        disks[name]["busy"] = round(max(0.0, min(100.0, float(v))), 1)
                s["disks"] = disks
                s["disk"] = max([v["busy"] for v in disks.values()] or [0])
                # compteurs Windows (bridage CPU, GPU)
                c = self.counters
                if c and now - c.get("_at", 0) < 4:
                    if c.get("perf") is not None:
                        s["perf"] = c["perf"]
                    if c.get("gpu") is not None:
                        s["gpu"] = c["gpu"]
                # processus
                seen = set()
                top = []
                per_name = defaultdict(lambda: [0.0, 0, 0])
                for p in psutil.process_iter(["name"]):
                    if p.pid == 0:
                        continue
                    seen.add(p.pid)
                    try:
                        if p.pid not in procs:
                            procs[p.pid] = [p, None]
                            p.cpu_percent(None)
                        proc, last_io = procs[p.pid]
                        with proc.oneshot():
                            cpu = proc.cpu_percent(None) / ncpu
                            rss = proc.memory_info().rss
                            io = None
                            try:
                                ic = proc.io_counters()
                                io = ic.read_bytes + ic.write_bytes
                            except Exception:
                                pass
                        dio = (io - last_io) if (io is not None and last_io is not None and io >= last_io) else 0
                        procs[p.pid][1] = io
                        nm = p.info["name"] or "?"
                        g = per_name[nm]
                        g[0] += cpu
                        g[1] += dio
                        g[2] += rss
                    except Exception:
                        continue
                for pid in list(procs):
                    if pid not in seen:
                        del procs[pid]
                for nm, (cpu, dio, rss) in per_name.items():
                    st = self.proc_stats[nm]
                    st["cpu_sum"] += cpu
                    st["cpu_max"] = max(st["cpu_max"], cpu)
                    st["io"] += dio
                    st["ram_max"] = max(st["ram_max"], rss)
                    st["seen"] += 1
                    top.append((nm, cpu, dio))
                s["top_cpu"] = [[n, round(c, 1)] for n, c, _ in sorted(top, key=lambda x: -x[1])[:3] if c >= 1]
                s["top_io"] = [[n, round(i / dt / 1048576, 1)] for n, _, i in sorted(top, key=lambda x: -x[2])[:3] if i > 512 * 1024]
                self.samples.append(s)
            self.state = "done"
        except Exception as exc:
            self.error = str(exc)
            self.state = "error"
        finally:
            self.stop_flag = True
            if self.ps:
                try:
                    self.ps.kill()
                except Exception:
                    pass

    def progress(self, since=0):
        return {"state": self.state, "elapsed": time.time() - self.started, "seconds": self.seconds,
                "samples": self.samples[since:], "count": len(self.samples), "disk_names": self.disk_names, "error": self.error}

    def summary(self):
        S = self.samples
        n = len(S) or 1
        frac = lambda f: sum(1 for s in S if f(s)) / n
        avg = lambda k: sum(s.get(k) or 0 for s in S) / n
        disk_keys = sorted({k for s in S for k in s.get("disks", {})})
        dstats = []
        for k in disk_keys:
            vals = [s["disks"][k] for s in S if k in s.get("disks", {})]
            if not vals:
                continue
            lats = sorted(v["lat"] for v in vals if v["ops"] > 0)
            dstats.append({"key": k, "name": self.disk_names.get(k, k), "busy_avg": sum(v["busy"] for v in vals) / len(vals),
                           "busy90": sum(1 for v in vals if v["busy"] >= 90) / len(vals),
                           "lat_avg": (sum(lats) / len(lats)) if lats else 0, "lat_p95": lats[int(len(lats) * .95)] if lats else 0,
                           "mbs_max": max(v["mbs"] for v in vals)})
        perf_s = [s for s in S if s.get("perf") is not None]
        thr = [s for s in perf_s if s["cpu"] >= 50 and s["perf"] < 70]
        procs = []
        for nm, st in self.proc_stats.items():
            procs.append({"name": nm, "cpu_avg": st["cpu_sum"] / n, "cpu_max": st["cpu_max"], "io_mb": st["io"] / 1048576, "ram_max": st["ram_max"]})
        out = {
            "seconds": S[-1]["t"] if S else 0, "n": len(S),
            "cpu_avg": avg("cpu"), "cpu95": frac(lambda s: s["cpu"] >= 95), "ram_avg": avg("ram"), "ram_max": max([s["ram"] for s in S] or [0]),
            "ram90": frac(lambda s: s["ram"] >= 90),
            "gpu_avg": (sum(s["gpu"] for s in S if s.get("gpu") is not None) / max(1, sum(1 for s in S if s.get("gpu") is not None))) if any(s.get("gpu") is not None for s in S) else None,
            "gpu97": frac(lambda s: (s.get("gpu") or 0) >= 97),
            "perf_avail": bool(perf_s), "perf_min": min([s["perf"] for s in perf_s] or [0]), "throttle": len(thr) / n,
            "disks": dstats,
            "top_cpu": sorted(procs, key=lambda p: -p["cpu_avg"])[:8],
            "top_io": sorted([p for p in procs if p["io_mb"] > 1], key=lambda p: -p["io_mb"])[:8],
            "top_ram": sorted(procs, key=lambda p: -p["ram_max"])[:8],
        }
        out["findings"] = analyze_recording(out)
        return out


def analyze_recording(r):
    out = []
    add = out.append
    if r["n"] < 5:
        return [F("info", "Enregistrement", "Enregistrement trop court", "Laisse tourner au moins 30 secondes pendant que ça rame.")]
    tc = r["top_cpu"][:3]
    ti = r["top_io"][:3]
    names = lambda L, f: ", ".join(f(p) for p in L) if L else "—"
    for d in r["disks"]:
        if d["busy90"] >= .2:
            add(F("bad", "Disque", "Disque saturé %d %% du temps (%s)" % (round(d["busy90"] * 100), d["name"]),
                  "Le disque était à fond pendant une bonne partie de l'enregistrement : tout ce qui doit lire un fichier attend. Ceux qui l'utilisaient le plus : %s." % names(ti, lambda p: "%s (%s)" % (p["name"], fmt(p["io_mb"] * 1048576))),
                  "Si c'est un disque dur, c'est la raison principale : passe Windows et les jeux sur un SSD.", "rec_disk"))
        elif d["lat_p95"] >= 150 or d["lat_avg"] >= 40:
            add(F("bad" if d["lat_p95"] >= 400 else "warn", "Disque", "Le disque répond lentement (%s)" % d["name"],
                  "Temps de réponse moyen %.0f ms, pointes à %.0f ms (un SSD répond en moins de 1 ms, un disque dur en ~10 ms)." % (d["lat_avg"], d["lat_p95"]),
                  "Des pointes à plusieurs centaines de ms = disque fatigué, câble défaillant ou disque dur saturé.", "rec_lat"))
    if r["cpu95"] >= .2:
        add(F("warn", "Processeur", "Processeur à fond %d %% du temps" % round(r["cpu95"] * 100),
              "Les plus gourmands : %s." % names(tc, lambda p: "%s (%.0f %% en moyenne)" % (p["name"], p["cpu_avg"])),
              "Si un programme inconnu consomme beaucoup, vérifie ce que c'est (ça peut être un logiciel indésirable).", "rec_cpu"))
    if r["perf_avail"] and r["throttle"] >= .15:
        add(F("bad", "Processeur", "Le processeur ralentit sous la charge",
              "Sa performance est descendue jusqu'à %d %% de sa vitesse normale alors qu'il travaillait. Typique d'une surchauffe ou d'un bridage d'alimentation." % r["perf_min"],
              "Vérifie le ventirad (bien serré, film plastique retiré, pâte thermique), le mode d'alimentation et la poussière.", "rec_throttle"))
    if r["ram90"] >= .15:
        add(F("bad", "Mémoire", "Mémoire pleine %d %% du temps" % round(r["ram90"] * 100),
              "Quand la RAM est pleine, Windows déplace des données sur le disque : gros ralentissements. Les plus gourmands : %s." % names(r["top_ram"][:3], lambda p: "%s (%s)" % (p["name"], fmt(p["ram_max"]))),
              "Ajoute de la RAM ou ferme les applis lourdes (navigateur avec beaucoup d'onglets).", "rec_ram"))
    if r["gpu_avg"] is not None and r["gpu97"] >= .5:
        add(F("info", "Graphismes", "La carte graphique tourne à fond",
              "Normal en jeu : c'est elle qui limite les FPS. Si ça saccade, baisse la qualité graphique ou active DLSS / FSR.", key="rec_gpu"))
    if not [f for f in out if f["sev"] in ("bad", "warn")]:
        add(F("good", "Enregistrement", "Rien d'anormal pendant l'enregistrement",
              "Processeur, mémoire et disques sont restés sous contrôle.",
              "Relance-le au moment exact où ça rame (par exemple juste avant de lancer le jeu qui saccade).", "rec_ok"))
    order = {"bad": 0, "warn": 1, "info": 2, "good": 3}
    out.sort(key=lambda f: order[f["sev"]])
    return out


# --------------------------------------------------------------------------- rapport pour Claude
def _d(t):
    tt = _parse_time(t) if isinstance(t, str) else t
    return datetime.fromtimestamp(tt).strftime("%d/%m %H:%M") if tt else "?"


def report(job, rec=None):
    L = []
    w = L.append
    sev_lbl = {"bad": "🔴", "warn": "🟠", "info": "🔵", "good": "🟢"}
    w("# Check-up Tomap — diagnostic de lenteur")
    w("")
    w("_Généré le %s par Tomap (lecture seule)._" % time.strftime("%d/%m/%Y à %H:%M"))
    w("_Claude : analyse ces données et dis-moi la cause la plus probable des lenteurs, puis quoi faire dans l'ordre. (Ajoute tes symptômes : lent au démarrage, saccades en jeu, gels…)_")
    w("")
    if job and job.state == "done":
        d = job.data
        w("## Constats automatiques (score %d/100)" % score(job.findings))
        if job.previous:
            pv = job.previous
            w("_Check-up précédent du %s : %d/100. Réglé depuis : %s. Nouveau : %s._" % (_d(pv["time"]), pv["score"], ", ".join(pv["fixed"]) or "rien", ", ".join(pv["new"]) or "rien"))
        for f in job.findings:
            w("- %s **%s** — %s%s" % (sev_lbl[f["sev"]], f["title"], f["detail"], (" → " + f["fix"]) if f.get("fix") else ""))
        w("")
        osd = d.get("os") or {}
        w("## Configuration")
        w("- Windows : %s (build %s) · admin : %s" % (osd.get("caption"), osd.get("build"), "oui" if d.get("admin") else "non"))
        for c in as_list(d.get("cpu")):
            w("- Processeur : %s · %s cœurs / %s threads · max %s MHz" % (c.get("name"), c.get("cores"), c.get("threads"), c.get("max_mhz")))
        b = d.get("board") or {}
        if b:
            w("- Carte mère : %s %s · BIOS %s (%s)" % (b.get("maker"), b.get("model"), b.get("bios"), (b.get("bios_date") or "")[:10]))
        for s in as_list(d.get("ram")):
            w("- RAM : %s · %s MT/s (annoncé %s) · slot %s / %s · %s %s · type %s" % (fmt(s.get("cap")), s.get("conf"), s.get("speed"), s.get("slot"), s.get("bank"), s.get("maker"), s.get("part"), s.get("type")))
        if d.get("ram_slots"):
            w("- Emplacements RAM sur la carte mère : %s" % d["ram_slots"])
        for x in as_list(d.get("disks")):
            w("- Disque %s : %s · %s %s · %s · santé %s · SMART %s · lettres %s%s" % (
                x.get("id"), x.get("name"), x.get("media"), x.get("bus"), fmt(x.get("size")), x.get("health"), x.get("smart"),
                ",".join(as_list(x.get("letters"))) or "—", " · **disque système**" if x.get("system") else ""))
            extra = {k: x.get(k) for k in ("temp", "wear", "read_err", "write_err", "hours") if x.get(k) not in (None, "")}
            if extra:
                w("  - fiabilité : %s" % ", ".join("%s=%s" % kv for kv in extra.items()))
        for v in as_list(d.get("volumes")):
            w("- Volume %s : %s libres sur %s (%s)" % (v.get("letter"), fmt(v.get("free")), fmt(v.get("size")), v.get("fs")))
        for g in as_list(d.get("gpus")):
            w("- GPU : %s · pilote %s du %s · affichage %sx%s @ %s Hz · état %s" % (g.get("name"), g.get("driver"), (g.get("driver_date") or "")[:10], g.get("hres"), g.get("vres"), g.get("hz"), g.get("status")))
        for m in as_list(d.get("displays")):
            w("- Écran : %s · %sx%s à %s Hz (max %s Hz) · sur %s" % (m.get("name"), m.get("w"), m.get("h"), m.get("hz"), m.get("max_hz"), m.get("gpu")))
        w("- Type : %s" % ("PC portable" if d.get("laptop") else "PC fixe") + (" · %s" % d["model"] if d.get("model") else ""))
        w("- Mode d'alimentation : %s" % (d.get("power") or "?").strip())
        w("- Démarrage rapide : %s · redémarrage en attente : %s" % ({1: "activé", 0: "désactivé"}.get(d.get("fast_startup"), "?"), "oui" if d.get("reboot_pending") else "non"))
        w("- Antivirus : %s" % (", ".join("%s (état %s)" % (a.get("name"), a.get("state")) for a in as_list(d.get("av"))) or "?"))
        if as_list(d.get("thermal")):
            w("- Zones thermiques ACPI : %s °C (souvent peu fiable)" % ", ".join(str(t) for t in as_list(d.get("thermal"))))
        for p in as_list(d.get("pagefile")):
            w("- Fichier d'échange : %s · %s Mo alloués · pic %s Mo" % (p.get("name"), p.get("alloc_mb"), p.get("peak_mb")))
        w("")
        live = d.get("live") or {}
        if live.get("procs"):
            w("## En ce moment (%d processus, CPU %s %%, RAM %s %%)" % (live.get("nprocs", 0), live.get("cpu"), (live.get("ram") or {}).get("percent")))
            for p in live["procs"][:12]:
                w("- %s ×%d : %s RAM, %.1f %% CPU" % (p["name"], p["n"], fmt(p["ram"]), p["cpu"]))
            w("")
        st = as_list(d.get("startup"))
        w("## Programmes au démarrage (%d actifs)" % len([x for x in st if not x.get("off")]))
        for x in st:
            w("- %s%s — `%s`" % (x.get("name"), " (désactivé)" if x.get("off") else "", (x.get("cmd") or "")[:140]))
        boots = as_list(d.get("boots"))
        if boots:
            w("- Durées de démarrage : " + ", ".join("%s → %s s" % (_d(b.get("t")), int(b.get("boot_ms") or 0) // 1000) for b in boots))
        for x in as_list(d.get("boot_slow"))[:15]:
            w("  - ralentit le démarrage : %s (%s) +%s ms" % (x.get("name"), x.get("file"), x.get("degr_ms")))
        w("")
        bad_dev = as_list(d.get("bad_devices"))
        if bad_dev:
            w("## Périphériques en erreur")
            for x in bad_dev:
                w("- %s (classe %s, code %s)" % (x.get("name"), x.get("cls"), x.get("code")))
            w("")
        w("## Journaux Windows (14 derniers jours)")
        for key, lbl in (("ev_crash", "Arrêts brutaux / écrans bleus"), ("ev_whea", "Erreurs matérielles WHEA"), ("ev_disk", "Erreurs disque"), ("ev_gpu", "Plantages pilote graphique"), ("ev_app", "Applis plantées / figées")):
            ev = as_list(d.get(key))
            w("### %s : %d" % (lbl, len(ev)))
            for e in ev[:10]:
                w("- %s · id %s · %s · %s" % (_d(e.get("t")), e.get("id"), e.get("src"), (e.get("app") or (e.get("msg") or "").split("\n")[0])[:200]))
        w("")
    else:
        w("_Check-up complet non lancé._")
        w("")
    if rec is not None and rec.samples:
        r = rec.summary()
        w("## Enregistrement en direct (%d s)" % r["seconds"])
        for f in r["findings"]:
            w("- %s **%s** — %s" % (sev_lbl[f["sev"]], f["title"], f["detail"]))
        w("- CPU moyen %.0f %% (≥95 %% : %.0f %% du temps) · RAM moyenne %.0f %% (max %.0f %%)" % (r["cpu_avg"], r["cpu95"] * 100, r["ram_avg"], r["ram_max"]))
        if r["gpu_avg"] is not None:
            w("- GPU moyen %.0f %%" % r["gpu_avg"])
        if r["perf_avail"]:
            w("- Performance CPU minimale : %s %% · bridage sous charge %.0f %% du temps" % (r["perf_min"], r["throttle"] * 100))
        for dk in r["disks"]:
            w("- Disque %s : occupé %.0f %% en moyenne, ≥90 %% pendant %.0f %% du temps · latence moy. %.1f ms, p95 %.0f ms · max %.1f Mo/s" % (dk["name"], dk["busy_avg"], dk["busy90"] * 100, dk["lat_avg"], dk["lat_p95"], dk["mbs_max"]))
        w("- Top CPU : " + ", ".join("%s %.1f %% (max %.0f)" % (p["name"], p["cpu_avg"], p["cpu_max"]) for p in r["top_cpu"][:6]))
        w("- Top disque : " + (", ".join("%s %s" % (p["name"], fmt(p["io_mb"] * 1048576)) for p in r["top_io"][:6]) or "—"))
        w("- Top RAM : " + ", ".join("%s %s" % (p["name"], fmt(p["ram_max"])) for p in r["top_ram"][:6]))
        w("")
        w("### Chronologie (par tranches de 10 s : CPU / RAM / disque le plus occupé / GPU, max sur la tranche)")
        for i in range(0, len(rec.samples), 10):
            ch = rec.samples[i:i + 10]
            gp = [s["gpu"] for s in ch if s.get("gpu") is not None]
            pf = [s["perf"] for s in ch if s.get("perf") is not None]
            tops = defaultdict(float)
            for s in ch:
                for nm, c in s.get("top_cpu", []):
                    tops[nm] = max(tops[nm], c)
            w("- %3d s : CPU %3.0f · RAM %3.0f · disque %3.0f%s%s · %s" % (
                ch[0]["t"], max(s["cpu"] for s in ch), max(s["ram"] for s in ch), max(s["disk"] for s in ch),
                (" · GPU %3.0f" % max(gp)) if gp else "", (" · perf CPU min %s" % min(pf)) if pf else "",
                ", ".join("%s %.0f%%" % kv for kv in sorted(tops.items(), key=lambda x: -x[1])[:2])))
        w("")
    return "\n".join(L)


def save_report(text):
    from report import documents_dir
    base = os.path.join(documents_dir(), "Tomap")
    os.makedirs(base, exist_ok=True)
    path = os.path.join(base, "Check-up %s.md" % time.strftime("%Y-%m-%d %H%M"))
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def relaunch_as_admin(extra=("--checkup",)):
    """Relance Tomap avec les droits administrateur (Windows affiche sa demande de confirmation)."""
    if not IS_WIN:
        raise RuntimeError("Windows uniquement")
    import ctypes
    q = lambda a: '"%s"' % (a + "\\" if a.endswith("\\") else a)     # « "C:\" » couperait la ligne de commande : le dernier \ est doublé
    extra = list(extra)
    if getattr(sys, "frozen", False):
        exe, params = sys.executable, " ".join(q(a) for a in extra)
    else:
        exe = sys.executable.replace("python.exe", "pythonw.exe") if sys.executable.lower().endswith("python.exe") else sys.executable
        params = " ".join(q(a) for a in [os.path.abspath(sys.argv[0])] + extra)
    # même précaution que pour les mises à jour : le nouvel exe ne doit pas hériter des variables de PyInstaller
    for k in [k for k in os.environ if k.upper().startswith(("_PYI", "_MEI"))]:
        os.environ.pop(k, None)
    os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    r = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
    if r <= 32:
        raise RuntimeError("relance refusée")
