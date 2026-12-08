"""Development comparison of Overture Places with an OSM SQLite catalogue."""
import argparse
import json
import math
import sqlite3
from pathlib import Path

from experiments.place_catalog import norm


def features(path):
    path=Path(path)
    if path.stat().st_size<=5_000_000:
        yield from json.loads(path.read_text(encoding='utf-8'))['features']
    else:
        try:import ijson
        except ImportError:raise RuntimeError('Large GeoJSON requires: python -m pip install ijson') from None
        with path.open('rb') as stream:yield from ijson.items(stream,'features.item')


def distance_m(a,b,c,d):
    p1,p2=math.radians(a),math.radians(c)
    x=math.sin((p2-p1)/2)**2+math.cos(p1)*math.cos(p2)*math.sin(math.radians(d-b)/2)**2
    return 12742000*math.asin(min(1,math.sqrt(x)))


def compare(db_path,geojson_path,max_features=5000):
    if type(max_features) is not int or not 1<=max_features<=100000:raise ValueError('Invalid sample limit')
    con=sqlite3.connect(Path(db_path).resolve().as_uri()+'?mode=ro',uri=True)
    try:
        osm_count=con.execute('SELECT count(*) FROM places').fetchone()[0]
        inspected=named=addresses=probable=ambiguous=0;examples=[]
        for feature in features(geojson_path):
            if inspected>=max_features:break
            inspected+=1
            props=feature.get('properties') or {};names=props.get('names') or {}
            name=names.get('primary') if isinstance(names,dict) else None
            if not isinstance(name,str) or not name.strip():continue
            named+=1
            address=props.get('addresses') or []
            if isinstance(address,list) and any(isinstance(v,dict) and v.get('freeform') for v in address):addresses+=1
            geometry=feature.get('geometry') or {};coords=geometry.get('coordinates')
            if geometry.get('type')!='Point' or not isinstance(coords,list) or len(coords)<2:continue
            lon,lat=coords[:2]
            if type(lat) not in (int,float) or type(lon) not in (int,float) or not math.isfinite(lat+lon):continue
            matches=con.execute('SELECT source_id,name,latitude,longitude FROM places WHERE name_norm=? LIMIT 20',(norm(name),)).fetchall()
            close=[(row[0],distance_m(lat,lon,row[2],row[3])) for row in matches if distance_m(lat,lon,row[2],row[3])<=100]
            if len(close)==1:
                probable+=1
                if len(examples)<10:examples.append({'overture_id':feature.get('id'),'osm_source_id':close[0][0],'distance_m':round(close[0][1])})
            elif len(close)>1:ambiguous+=1
        return {'osm_places_total':osm_count,'overture_features_inspected':inspected,'named':named,
                'with_freeform_address':addresses,'probable_exact_name_within_100m':probable,
                'ambiguous_matches':ambiguous,'examples_for_manual_review':examples,
                'caveat':'Bounded exploratory sample, not a population coverage estimate; matches are candidates, never automatic identity joins.'}
    finally:con.close()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',required=True);p.add_argument('--geojson',required=True)
    p.add_argument('--max-features',type=int,default=5000)
    args=p.parse_args()
    print(json.dumps(compare(args.db,args.geojson,args.max_features),ensure_ascii=False,indent=2))


if __name__=='__main__':main()
