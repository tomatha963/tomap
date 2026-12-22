<p align="center">
  <img src="web/icon.png" width="112" alt="Icône Tomap">
</p>

<h1 align="center">Tomap</h1>

<p align="center">
  <b>Comprends enfin ce qui remplit ton PC.</b><br>
  Analyseur d'espace disque et check-up pour Windows, en lecture seule, by Tomatha.
</p>

<p align="center">
  <a href="https://github.com/tomatha963/tomap/releases/latest/download/Tomap.exe"><b>⬇ Télécharger Tomap.exe</b></a>
  &nbsp;·&nbsp; Windows 10 / 11 &nbsp;·&nbsp; gratuit &nbsp;·&nbsp; rien à installer
</p>

<p align="center">
  <img src="docs/screens/01-vue-ensemble.webp" alt="Vue d'ensemble de Tomap" width="900">
</p>

## Tomap en 40 secondes

https://github.com/user-attachments/assets/a2cfd81b-bbbe-447f-8edc-ac8475af7608

<sub>Active le son 🔊 (vidéo tournée avec la version 1.1, l'interface a changé depuis)</sub>

## Ce que fait Tomap

- **Ne supprime rien.** Tomap lit tes disques et te montre où part chaque giga. C'est toi qui décides quoi faire ensuite.
- **La carte** : chaque bloc est un dossier, à sa vraie taille. Un clic pour plonger dedans, une vue par ancienneté pour repérer les vieux dossiers.
- **Nettoyage** : caches, fichiers temporaires, corbeille… ce qui part sans risque, ce qui est à trier, et le bon endroit pour le faire.
- **Applis & jeux** : combien pèse chaque jeu ou logiciel, et depuis quand tu ne l'as pas ouvert.
- **Recherche (Ctrl+K), gros fichiers, catégories, doublons** : retrouve ce qui prend de la place.
- **Évolution** : ce qui a grossi depuis la dernière fois, et la date où ton disque sera plein à ce rythme.
- **Check-up** : si ton PC rame, Tomap cherche pourquoi (disque plein, RAM, pilote, écran, démarrage…) et t'explique quoi faire.
- **Exporter pour Claude** : un rapport prêt à coller dans ton assistant pour qu'il te prépare un plan de nettoyage.

## Aperçu

<table>
  <tr>
    <td width="50%"><img src="docs/screens/02-carte.webp" alt="La carte des dossiers"><br><sub><b>La carte</b> : chaque bloc est un dossier, à sa vraie taille.</sub></td>
    <td width="50%"><img src="docs/screens/03-carte-dossier.webp" alt="Zoom dans un dossier"><br><sub><b>Un clic</b> et tu entres dans le dossier.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screens/04-nettoyage.webp" alt="Plan de nettoyage"><br><sub><b>Nettoyage</b> : ce qui part sans risque, et où aller pour le vider.</sub></td>
    <td width="50%"><img src="docs/screens/05-applis-jeux.webp" alt="Applis et jeux"><br><sub><b>Applis &amp; jeux</b> : leur poids et leur dernière utilisation.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screens/06-anciennete.webp" alt="Carte par ancienneté"><br><sub><b>Ancienneté</b> : en bleu, ce que tu n'as pas touché depuis longtemps.</sub></td>
    <td width="50%"><img src="docs/screens/07-evolution.webp" alt="Évolution du disque"><br><sub><b>Évolution</b> : à ce rythme, ton disque est plein quand ?</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screens/08-recherche.webp" alt="Recherche"><br><sub><b>Ctrl+K</b> : retrouve un fichier ou un dossier.</sub></td>
    <td width="50%"><img src="docs/screens/09-gros-fichiers.webp" alt="Gros fichiers"><br><sub><b>Gros fichiers</b> : les plus lourds, avec leur date.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screens/10-analyse.webp" alt="Analyse en direct"><br><sub><b>L'analyse</b> montre les plus gros dossiers en direct.</sub></td>
    <td width="50%"><img src="docs/screens/11-check-up.webp" alt="Check-up du PC"><br><sub><b>Check-up</b> : une note et ce qui ralentit ton PC.</sub></td>
  </tr>
  <tr>
    <td colspan="2" align="center"><img src="docs/screens/12-mode-clair.webp" alt="Mode clair" width="50%"><br><sub><b>Mode clair</b> aussi.</sub></td>
  </tr>
</table>

<sub>Captures faites sur un PC de démonstration.</sub>

## Installer

1. Télécharge **[Tomap.exe](https://github.com/tomatha963/tomap/releases/latest/download/Tomap.exe)**.
2. Double-clique dessus. C'est tout, il n'y a rien à installer.
3. Si Windows affiche « Windows a protégé votre ordinateur », clique sur **Informations complémentaires** puis **Exécuter quand même**. L'avertissement vient du fait que l'app n'est pas signée par un éditeur payant, pas d'un problème dans le fichier.

## Questions

**Tomap peut-il effacer mes fichiers ?**
Non. Il ne fait que lire. Les boutons ouvrent l'Explorateur ou les Paramètres de Windows, et c'est toi qui fais le ménage. Tomap n'écrit que ses propres données : ses réglages et l'historique des analyses dans `%LOCALAPPDATA%\Tomap`, et les rapports que tu exportes dans `Documents\Tomap`.

**Mes données partent-elles quelque part ?**
Non. L'analyse se fait sur ton PC. Le seul accès réseau sert à vérifier s'il existe une nouvelle version sur GitHub, et à la télécharger si tu cliques sur « Mettre à jour ».

**Combien de temps dure une analyse ?**
Ça dépend du nombre de fichiers et du disque : bien plus long sur un disque dur que sur un SSD. Ensuite, Tomap rouvre directement ta dernière analyse.

**Comment je mets à jour ?**
Depuis l'app : une carte « Mise à jour dispo » apparaît en bas à gauche quand une version sort.

---

<sub>Pour le développement : chaque modification poussée sur <code>main</code> avec un nouveau numéro dans <code>version.txt</code> est construite automatiquement par GitHub Actions et publiée dans les Releases.</sub>
