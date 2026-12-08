"""Development comparison of Overture Places with an OSM SQLite catalogue."""
import argparse
import html
import json
import math
import sqlite3
from decimal import Decimal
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
        inspected=named=addresses=probable=ambiguous=matched_addresses=0;examples=[]
        for feature in features(geojson_path):
            if inspected>=max_features:break
            inspected+=1
            props=feature.get('properties') or {};names=props.get('names') or {}
            name=names.get('primary') if isinstance(names,dict) else None
            if not isinstance(name,str) or not name.strip():continue
            named+=1
            address=props.get('addresses') or []
            freeform=next((v['freeform'] for v in address if isinstance(v,dict)
                           and isinstance(v.get('freeform'),str) and v['freeform'].strip()),None) if isinstance(address,list) else None
            if freeform:addresses+=1
            geometry=feature.get('geometry') or {};coords=geometry.get('coordinates')
            if geometry.get('type')!='Point' or not isinstance(coords,list) or len(coords)<2:continue
            lon,lat=coords[:2]
            if type(lat) not in (int,float,Decimal) or type(lon) not in (int,float,Decimal):continue
            lat,lon=float(lat),float(lon)
            if not math.isfinite(lat) or not math.isfinite(lon) or not -90<=lat<=90 or not -180<=lon<=180:continue
            matches=con.execute('SELECT source_id,name,latitude,longitude FROM places WHERE name_norm=? LIMIT 20',(norm(name),)).fetchall()
            close=[(row[0],distance_m(lat,lon,row[2],row[3])) for row in matches if distance_m(lat,lon,row[2],row[3])<=100]
            if len(close)==1:
                probable+=1
                if freeform:matched_addresses+=1
                confidence=props.get('confidence')
                if type(confidence) in (float,int,Decimal):confidence=float(confidence)
                elif confidence is not None:confidence=None
                if confidence is not None and not math.isfinite(confidence):confidence=None
                if len(examples)<10:examples.append({'overture_id':feature.get('id'),'overture_name':name,
                    'osm_source_id':close[0][0],'distance_m':round(close[0][1]),
                    'candidate_address':freeform,'confidence':confidence})
            elif len(close)>1:ambiguous+=1
        return {'osm_places_total':osm_count,'overture_features_inspected':inspected,'named':named,
                'with_freeform_address':addresses,'probable_exact_name_within_100m':probable,
                'probable_matches_with_candidate_address':matched_addresses,
                'ambiguous_matches':ambiguous,'examples_for_manual_review':examples,
                'caveat':'Bounded exploratory sample, not a population coverage estimate; matches are candidates, never automatic identity joins.'}
    finally:con.close()


def render(report):
    def clean(value):
        return html.escape(str(value if value is not None else 'absente')).replace('|','&#124;').replace('\n',' ')
    lines=['# Comparaison exploratoire Overture / OSM', '',
           f"- Lieux OSM dans la base : {report['osm_places_total']}",
           f"- Premières entités Overture inspectées : {report['overture_features_inspected']}",
           f"- Avec nom : {report['named']} ; avec adresse libre : {report['with_freeform_address']}",
           f"- Correspondances possibles (même nom normalisé, dans un rayon de 100 m) : {report['probable_exact_name_within_100m']}",
           f"- Dont avec une adresse candidate : {report['probable_matches_with_candidate_address']}",
           f"- Correspondances ambiguës : {report['ambiguous_matches']}", '',
           '## Exemples à vérifier sur la carte', '']
    for row in report['examples_for_manual_review']:
        source_id=row['osm_source_id']
        # IDs must be OSM node/way IDs before being used as URL path segments.
        if not (isinstance(source_id,str) and source_id.split('/')[0] in ('node','way')
                and len(source_id.split('/'))==2 and source_id.split('/')[1].isdigit()):
            continue
        lines += [f"- {clean(row['overture_name'])} — [lieu OSM](https://www.openstreetmap.org/{source_id}) ; "
                  f"écart {row['distance_m']} m ; adresse proposée : {clean(row['candidate_address'])} ; "
                  f"confiance Overture : {clean(row['confidence'])}."]
    lines += ['', '## Interprétation', '',
              '- Les premières entités du fichier ne sont pas un échantillon représentatif ; ces chiffres ne mesurent pas la couverture générale.',
              '- Même nom et distance courte ne prouvent pas que les deux fiches désignent le même établissement.',
              '- Les adresses candidates ne sont pas vérifiées et peuvent provenir d’une source commune à OSM ; aucune adresse n’est ajoutée automatiquement à l’agent.', '']
    return '\n'.join(lines)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',required=True);p.add_argument('--geojson',required=True)
    p.add_argument('--max-features',type=int,default=5000)
    p.add_argument('--out-md')
    p.add_argument('--out-json')
    args=p.parse_args()
    report=compare(args.db,args.geojson,args.max_features)
    if args.out_md:Path(args.out_md).write_text(render(report),encoding='utf-8')
    if args.out_json:Path(args.out_json).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'report_md':args.out_md,'report_json':args.out_json,
                      'overture_features_inspected':report['overture_features_inspected'],
                      'probable_exact_name_within_100m':report['probable_exact_name_within_100m']}
                     if args.out_json or args.out_md else report,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
