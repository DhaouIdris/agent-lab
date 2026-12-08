"""Build a new catalogue from a downloaded Côte d'Ivoire OSM PBF (pyosmium)."""
import argparse
import hashlib
import json
import math
import sqlite3
from collections import Counter
from pathlib import Path

from experiments.place_catalog import norm, ATTRIBUTION

GEFABRIK='https://download.geofabrik.de/africa/ivory-coast-latest.osm.pbf'
AMENITIES={'restaurant':'restaurant','cafe':'cafe','bar':'bar',
           'fast_food':'fast_food','ice_cream':'ice_cream'}


def category(tags):
    if tags.get('tourism')=='hotel':return 'hotel'
    return AMENITIES.get(tags.get('amenity'))


def build(pbf,output,bbox=None):
    """Never overwrite an existing DB; relation-only geometries are not included."""
    try:import osmium
    except ImportError:raise RuntimeError('Install pyosmium: python -m pip install osmium') from None
    pbf=Path(pbf);output=Path(output)
    if not pbf.is_file() or pbf.suffix!='.pbf':raise ValueError('Expected a local .pbf file')
    if output.exists():raise ValueError('Output exists; choose a fresh path')
    if bbox is not None and (len(bbox)!=4 or not all(math.isfinite(x) for x in bbox) or bbox[0]>=bbox[2] or bbox[1]>=bbox[3]):
        raise ValueError('Invalid bbox: west south east north')
    digest=hashlib.sha256()
    with pbf.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):digest.update(chunk)
    con=sqlite3.connect(output)
    try:
        con.executescript('''CREATE TABLE places (source_id TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL, district TEXT, latitude REAL NOT NULL, longitude REAL NOT NULL, name_norm TEXT NOT NULL, district_norm TEXT NOT NULL);
        CREATE INDEX places_category ON places(category); CREATE INDEX places_district ON places(district_norm);
        CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);''')
        counts=Counter()
        class Collector(osmium.SimpleHandler):
            def save(self,obj,kind,coords):
                tags=obj.tags
                cat=category(tags);name=tags.get('name','').strip()
                if cat is None or not name:return
                counts['tagged_named']+=1
                if not coords:return
                lon=sum(x[0] for x in coords)/len(coords)
                lat=sum(x[1] for x in coords)/len(coords)
                if not math.isfinite(lon) or not math.isfinite(lat):return
                if bbox and not (bbox[0]<=lon<=bbox[2] and bbox[1]<=lat<=bbox[3]):return
                district=(tags.get('addr:suburb') or tags.get('addr:city') or '').strip()
                cur=con.execute('INSERT OR IGNORE INTO places VALUES (?,?,?,?,?,?,?,?)',
                            (f'{kind}/{obj.id}',name,cat,district,lat,lon,norm(name),norm(district)))
                counts['inserted' if cur.rowcount else 'duplicates']+=1
            def node(self,obj):
                if obj.location.valid():self.save(obj,'node',[(obj.location.lon,obj.location.lat)])
            def way(self,obj):
                coords=[(n.location.lon,n.location.lat) for n in obj.nodes if n.location.valid()]
                if coords:self.save(obj,'way',coords)
        Collector().apply_file(str(pbf),locations=True)
        if not counts['inserted']:raise ValueError('No matching OSM places; output not created')
        meta={'source':GEFABRIK,'attribution':ATTRIBUTION,'source_published_update':None,
              'file_sha256':digest.hexdigest(),'input_filename':pbf.name,'counts':dict(counts),
              'current_status_verified':False,
              'note':'OSM node/way tags at download time; way coordinates averaged; relations omitted. No opening, pricing, activity or address verification.'}
        con.executemany('INSERT INTO metadata VALUES (?,?)',[(k,json.dumps(v,ensure_ascii=False)) for k,v in meta.items()])
        con.commit()
    except Exception:
        con.close();output.unlink(missing_ok=True);raise
    con.close();return meta


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pbf',required=True);parser.add_argument('--out',required=True)
    parser.add_argument('--bbox',type=float,nargs=4,metavar=('WEST','SOUTH','EAST','NORTH'))
    args=parser.parse_args()
    print(json.dumps(build(args.pbf,args.out,args.bbox),ensure_ascii=False,indent=2))


if __name__=='__main__':main()
