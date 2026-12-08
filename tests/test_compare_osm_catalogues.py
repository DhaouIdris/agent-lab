import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from experiments.compare_osm_catalogues import render, summarize
from experiments.compare_overture import compare
from experiments.place_catalog import norm


def catalogue(path, source, rows):
    with closing(sqlite3.connect(path)) as con:
        con.executescript('''CREATE TABLE places (source_id TEXT PRIMARY KEY, name TEXT, category TEXT,
          district TEXT, latitude REAL, longitude REAL, name_norm TEXT, district_norm TEXT);
          CREATE TABLE metadata (key TEXT PRIMARY KEY,value TEXT NOT NULL);''')
        con.executemany('INSERT INTO places VALUES (?,?,?,?,?,?,?,?)',
                        [(*row, norm(row[1]), norm(row[3])) for row in rows])
        con.executemany('INSERT INTO metadata VALUES (?,?)',
                        [('source',json.dumps(source)),('file_sha256',json.dumps('a'*64)),
                         ('source_published_update',json.dumps(None))])
        con.commit()


class ComparisonTests(unittest.TestCase):
    def test_old_new_deltas_and_reproducible_markdown(self):
        with tempfile.TemporaryDirectory() as folder:
            old=Path(folder)/'old.db';new=Path(folder)/'new.db'
            catalogue(old,'old',[
                ('node/1','Café Étoile','cafe','',5.3,-4.0),
                ('node/2','Fermé ?','restaurant','Cocody',5.3,-4.0),
                ('way/3','Hôtel Alpha','hotel','',5.3,-4.0)])
            catalogue(new,'new',[
                ('node/1','Café Etoile','restaurant','Cocody',5.301,-4.0),
                ('way/3','Hôtel Beta','hotel','',5.3,-4.0),
                ('node/4','Nouveau ?','cafe','',5.3,-4.0)])
            report=summarize(old,new,['node/1','node/2'],sample_limit=3)
            self.assertEqual(report['counts'],{'same_osm_id':2,'only_old':1,'only_new':1,
                'category_changed':1,'normalized_name_changed':1,'position_changed_over_100m':1})
            self.assertEqual(report['examples']['focus'][1]['new'],None)
            self.assertEqual(report['examples']['focus'][0]['movement_m'],111)
            self.assertEqual(report['old']['missing_district'],2)
            self.assertEqual(report['new']['missing_district'],2)
            self.assertEqual(render(report),render(summarize(old,new,['node/1','node/2'],sample_limit=3)))
            self.assertIn('https://www.openstreetmap.org/node/1',render(report))
            self.assertIn('absent',render(report))
            with self.assertRaises(ValueError):summarize(old,new,['https://malicious.test'])

    def test_large_geojson_streams_decimal_coordinates(self):
        with tempfile.TemporaryDirectory() as folder:
            db=Path(folder)/'db.sqlite';geojson=Path(folder)/'overture.geojson'
            catalogue(db,'new',[('node/1','Café Étoile','cafe','',5.3,-4.0)])
            geojson.write_bytes(b' ' * 5_000_001)
            feature={'type':'Feature','id':'over/1',
                     'properties':{'names':{'primary':'Café Étoile'},
                                   'addresses':[{'freeform':'Rue A'}],'confidence':Decimal('0.9')},
                     'geometry':{'type':'Point','coordinates':[Decimal('-4.0'),Decimal('5.3')]}}
            with patch.dict('sys.modules',{'ijson':SimpleNamespace(items=lambda stream,path: iter([feature]))}):
                result=compare(db,geojson,max_features=1)
            self.assertEqual(result['probable_exact_name_within_100m'],1)
            self.assertEqual(result['examples_for_manual_review'][0]['confidence'],0.9)
            json.dumps(result,allow_nan=False)


if __name__=='__main__':unittest.main()
