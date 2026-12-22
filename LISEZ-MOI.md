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

- **Vue d'ensemble** : place occupée, nettoyage en bref, ce qui a changé depuis la dernière fois, points chauds. La dernière analyse se rouvre toute seule au lancement ; « Réanalyser » (F5) la refait.
- **Nettoyage** : ce qui part sans risque, ce qui est à trier et ce qui est bon à savoir, avec un bouton vers le bon endroit de Windows. Coche ce qui est fait, réanalyse pour voir la place gagnée.
- **Carte** : les dossiers et leurs sous-dossiers à leur vraie taille, par catégorie ou par ancienneté. Clic pour entrer, Retour arrière pour remonter.
- **Applis & jeux** : poids et dernière utilisation de chaque programme (Steam, Epic, Riot, applis Windows…).
- **Gros fichiers** : les plus lourds, filtrables par nom, catégorie ou date.
- **Catégories** : répartition et extensions.
- **Doublons** : fichiers identiques et espace gaspillé.
- **Évolution** : courbe d'occupation, prévision, comparaison de deux analyses.
- **Recherche** : Ctrl+K, partout dans l'app. **Clic droit** sur un fichier ou un dossier : ouvrir dans l'Explorateur, voir sur la carte, copier le chemin.
- **Check-up** (section Diagnostic) : cherche ce qui fait ramer le PC. Vérifie le disque système, la santé des disques, la RAM, la carte graphique, la fréquence des écrans, les pilotes manquants, les programmes au démarrage et 14 jours de journaux d'erreurs. L'**enregistrement en direct** note chaque seconde ce qui sature et quel programme en est responsable : lance-le pendant que ça rame. « En administrateur » donne un check-up plus complet.
- **Exporter pour Claude** (bouton orange en haut) : crée un rapport complet et **le copie dans le presse-papiers**. Colle-le dans Claude pour décider quoi nettoyer. Une copie est aussi enregistrée dans `Documents\Tomap`.

Tout est en lecture seule. Tomap n'écrit que ses propres données : `%LOCALAPPDATA%\Tomap` (réglages, analyses, historique) et `Documents\Tomap` (rapports exportés).

## Fichiers

- `app.py` : la fenêtre. `server.py` : le serveur local (127.0.0.1 seulement). `paths.py` : dossiers et réglages.
- `scanner.py` : l'analyse. `native/tomapscan.c` + `native.py` : le lecteur de dossiers rapide, en C. Sans lui, l'analyse marche quand même, en plus lent. `rules.py` : les catégories.
- `insights.py` : le plan de nettoyage. `apps.py` : applis et jeux. `dupes.py` : doublons. `history.py` : évolution. `drives.py` : les disques.
- `checkup.py` : check-up et enregistrement en direct. `report.py` : rapport pour Claude. `updater.py` : mises à jour.
- `web/` : l'interface, sans aucune dépendance en ligne. `tests/` : lancés à chaque construction, avec un essai du vrai Tomap.exe avant publication.
