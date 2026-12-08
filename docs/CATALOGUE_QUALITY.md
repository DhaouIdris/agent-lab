# Contrôler le nouveau catalogue avant de l'utiliser dans l'agent

Ces scripts lisent les bases SQLite en mode lecture seule. La base active `local_data/lieux.sqlite` n'est pas remplacée. Tous les exemples sont sélectionnés de façon déterministe pour faciliter la revue ; ce n'est pas un échantillonnage statistiquement représentatif.

Depuis la racine du dépôt, dans PowerShell sous VS Code :

```powershell
git switch master
git pull --ff-only
.\.venv\Scripts\python.exe -m experiments.compare_osm_catalogues `
  --old-db local_data/lieux.sqlite `
  --new-db local_data/lieux_osm_new.sqlite `
  --focus-id node/6990037695 `
  --focus-id node/5319106421 `
  --out-md local_data/catalogues_review.md `
  --out-json local_data/catalogues_review.json
code local_data/catalogues_review.md
```

Les deux IDs facultatifs ci-dessus sont ceux de Lorenzo lounge et Abbata restaurant utilisés pendant les essais. Supprime les options `--focus-id` si tu préfères lire seulement les exemples choisis par le script. Contrôle surtout les lieux présents dans une seule version, les catégories et positions modifiées et les repères importants pour les itinéraires. Une fiche absente ne prouve pas une fermeture. Une position de chemin OSM peut être la moyenne des sommets et non l'entrée du bâtiment.

## Comparaison Overture, si le fichier est déjà téléchargé

```powershell
Test-Path local_data/overture_abidjan.geojson
.\.venv\Scripts\python.exe -m pip install ijson
.\.venv\Scripts\python.exe -m experiments.compare_overture `
  --db local_data/lieux_osm_new.sqlite `
  --geojson local_data/overture_abidjan.geojson `
  --max-features 5000 `
  --out-md local_data/overture_review.md `
  --out-json local_data/overture_review.json
code local_data/overture_review.md
```

Si `Test-Path` renvoie `False`, le téléchargement borné par quartier est décrit dans [OPEN_DATA_REFRESH.md](OPEN_DATA_REFRESH.md). Ne télécharge pas toute la Côte d'Ivoire pour cette première comparaison. Le comparateur lit **les 5 000 premières entités du fichier**, pas un échantillon aléatoire : les totaux de correspondances et d'adresses ne mesurent donc pas la couverture générale. Il accepte les grands GeoJSON par lecture progressive avec `ijson`. Un même nom à moins de 100 mètres donne seulement une identité *candidate* ; vérifie les adresses proposées sur la carte avant d'en publier une. Les sources Overture peuvent recouper OSM et la qualité varie selon les lieux.

Pour archiver la provenance du fichier Overture :

```powershell
Get-FileHash local_data/overture_abidjan.geojson -Algorithm SHA256
```

Note également la date de téléchargement et, si elle est connue, la version de la diffusion Overture. Ne déduis pas la date des données OSM du nom `latest` : `source_published_update` reste inconnu tant que la date n'a pas été vérifiée.

## Avant de changer la base utilisée par le chatbot

Lire `catalogues_review.md` et `overture_review.md` et vérifier manuellement les repères des scénarios réels (hôtel de départ, restaurants les plus proches, changements de position, éventuels doublons et adresses). Rejouer les questions de proximité sur les **deux** bases avec les mêmes paramètres et lire les itinéraires. Aucune fusion automatique des fiches OSM et Overture ; prix, horaires, activité actuelle et adresse postale ne sont toujours pas garantis. Transmets les deux rapports Markdown et, si besoin d'un diagnostic précis, les deux petits JSON : les fichiers PBF et GeoJSON bruts ne sont pas nécessaires.
