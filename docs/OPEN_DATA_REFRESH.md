# Actualiser les lieux, puis mesurer Overture

Le catalogue actuel est issu d'un export OSM de 2022. L'extrait Côte d'Ivoire de [Geofabrik](https://download.geofabrik.de/africa/ivory-coast.html) est un fichier OSM `.pbf` récent, gratuit, sous obligations ODbL. La commande ci-dessous construit **un nouveau fichier**, sans toucher à `local_data/lieux.sqlite`. Elle traite les nœuds et chemins avec noms et catégories prises en charge ; les relations sont omises et la position d'un chemin est une moyenne de ses nœuds. Ce n'est pas une vérification d'ouverture ou de prix.

```powershell
.\.venv\Scripts\python.exe -m pip install osmium
New-Item -ItemType Directory -Force local_data | Out-Null
Invoke-WebRequest https://download.geofabrik.de/africa/ivory-coast-latest.osm.pbf -OutFile local_data/ivory-coast-latest.osm.pbf
.\.venv\Scripts\python.exe -m experiments.osm_refresh --pbf local_data/ivory-coast-latest.osm.pbf --out local_data/lieux_osm_new.sqlite
.\.venv\Scripts\python.exe -c "from experiments.place_catalog import search; print(search('local_data/lieux_osm_new.sqlite',category='restaurant',limit=3))"
```

Garder le catalogue initial pour comparer les IDs, les noms et la qualité sur un échantillon de lieux connus avant de changer `--db` dans `chat_cli`. L'audit comparatif lisible et ses commandes figurent dans [CATALOGUE_QUALITY.md](CATALOGUE_QUALITY.md). La date de publication du PBF n'est pas inventée : SHA-256 et nom de fichier sont enregistrés, et il faut noter séparément la date du téléchargement.

## Échantillon Overture Abidjan

[Overture Places](https://docs.overturemaps.org/guides/places/) est téléchargeable par zone. Son schéma et ses licences sont différents d'OSM. Pour une première comparaison, télécharger seulement les lieux d'une boîte autour d'Abidjan, puis mesurer le nombre de restaurants/cafés/hôtels nommés, les adresses disponibles et les rapprochements d'identité confirmés manuellement. Ne pas fusionner automatiquement sur le seul nom.

```powershell
.\.venv\Scripts\python.exe -m pip install overturemaps
overturemaps download --bbox=-4.3,5.1,-3.7,5.6 -f geojson --type=place -o local_data/overture_abidjan.geojson
.\.venv\Scripts\python.exe -m pip install ijson
.\.venv\Scripts\python.exe -m experiments.compare_overture --db local_data/lieux_osm_new.sqlite --geojson local_data/overture_abidjan.geojson --max-features 5000
```

Cette extraction peut être volumineuse ; le test comparatif doit rester sur quelques dizaines de lieux échantillonnés et enregistrer la version Overture. Overture ne fournit pas, à lui seul, de menus, prix et disponibilités garantis. ORS reste le moteur de calcul de trajets de l'agent. Les tarifs expérimentaux restent dans `data/abidjan_price_offers_dev.json` sans association automatique à un ID OSM.
