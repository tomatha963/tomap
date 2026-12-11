# Tomap — by Tomatha

Analyseur d'espace disque pour Windows, **en lecture seule** : il parcourt tes disques sans jamais modifier, déplacer ni supprimer un fichier.

## Installation la plus simple

Télécharge **Tomap.exe** sur https://github.com/tomatha963/tomap/releases/latest et lance-le. C'est tout : pas besoin de Python.
Les mises à jour se font ensuite **depuis l'app** : une carte « Mise à jour dispo » apparaît en bas à gauche, un clic et Tomap se met à jour puis redémarre.

## Installation depuis le code (optionnel)

1. Dézippe le dossier où tu veux (de préférence pas sur C:, par ex. `D:\Outils\Tomap`).
2. Double-clique sur **`build.bat`**.
   - Si Python n'est pas installé, le script propose de l'installer (Python 3.12 via winget). Relance ensuite `build.bat`.
   - La première construction prend 2 à 3 minutes.
3. **`Tomap.exe`** apparaît dans le dossier. Tu peux l'épingler à la barre des tâches et supprimer le reste.

> Clic droit sur `Tomap.exe` → **Exécuter en tant qu'administrateur** pour voir aussi les dossiers protégés par Windows.
> Si SmartScreen affiche un avertissement : « Informations complémentaires » → « Exécuter quand même » (normal pour une app faite maison).

## Dans l'app

- **Vue d'ensemble** : anneau d'occupation, barre par catégorie, recommandations (caches, téléchargements, cache Adobe, corbeille…) et points chauds.
- **Carte** : carte cliquable des dossiers + inspecteur à droite.
- **Gros fichiers** : les 1 000 plus lourds, filtrables par catégorie.
- **Catégories** : répartition et extensions.
- **Doublons** : fichiers identiques et espace gaspillé.
- **Évolution** : compare deux analyses (enregistrées dans `%LOCALAPPDATA%\Tomap\historique`).
- **Check-up** (section Diagnostic) : cherche ce qui fait ramer le PC. Vérifie le disque système (SSD ou disque dur), la santé des disques, la RAM (simple canal, profil XMP/EXPO), la carte graphique (écran branché sur la carte mère, fréquence de l'écran, pilote), les pilotes manquants, les programmes au démarrage et 14 jours de journaux d'erreurs. L'**enregistrement en direct** note chaque seconde ce qui sature (processeur, mémoire, disque, carte graphique) et quel programme en est responsable : lance-le pendant que ça rame. Tout est en lecture seule ; « Relancer en administrateur » donne un check-up plus complet.
- Thème clair / sombre en bas de la barre latérale.
- **Exporter pour Claude** (bouton orange en haut) : crée un rapport complet (résumé, catégories, pistes de nettoyage, points chauds, gros dossiers, 150 plus gros fichiers, doublons si tu les as cherchés, évolution) et **le copie dans le presse-papiers**. Colle-le dans Claude pour décider quoi nettoyer. Une copie est aussi enregistrée dans `Documents\Tomap`.

## Fichiers

`app.py` (fenêtre), `server.py` (serveur local 127.0.0.1), `scanner.py` (analyse et catégories), `checkup.py` (check-up et enregistrement en direct), `dupes.py`, `history.py`, `report.py` (rapport pour Claude), `updater.py` (mises à jour), `version.txt`, `web/` (interface, police Inter et graphiques dessinés sur mesure : aucun besoin d'Internet).
