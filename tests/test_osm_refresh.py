import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from experiments.osm_refresh import build,category
from experiments.place_catalog import search
from experiments.compare_overture import compare,render


class RefreshTests(unittest.TestCase):
    def test_category_mapping(self):
        self.assertEqual(category({'amenity':'ice_cream'}),'ice_cream')
        self.assertEqual(category({'tourism':'hotel'}),'hotel')
        self.assertIsNone(category({'amenity':'pharmacy'}))

    def test_output_is_new_and_reusable_by_existing_search(self):
        class Location:
            lon=-4.0;lat=5.3
            def valid(self):return True
        class Obj:
            id=42;location=Location()
            tags={'name':'Café Étoile','amenity':'cafe','addr:suburb':'Cocody'}
        class Handler:
            def apply_file(self,path,locations):self.node(Obj())
        with tempfile.TemporaryDirectory() as folder,patch.dict(sys.modules,{'osmium':types.SimpleNamespace(SimpleHandler=Handler)}):
            pbf=Path(folder)/'ivory-coast.osm.pbf';pbf.write_bytes(b'fake pbf for mocked parser')
            db=Path(folder)/'new.sqlite'
            meta=build(pbf,db,(-4.2,5.1,-3.8,5.5))
            self.assertEqual(meta['counts']['inserted'],1)
            self.assertIsNone(meta['source_published_update'])
            found=search(db,category='cafe',query='etoile')
            self.assertEqual(found['items'][0]['source_id'],'node/42')
            self.assertEqual(found['source'],meta['source'])
            self.assertIsNone(found['source_published_update'])
            overture=Path(folder)/'places.geojson'
            overture.write_text(json.dumps({'type':'FeatureCollection','features':[
                {'type':'Feature','id':'over/1','properties':{'names':{'primary':'Café Étoile'},
                 'addresses':[{'freeform':'Rue A'}]},'geometry':{'type':'Point','coordinates':[-4.0,5.3]}},
                {'type':'Feature','id':'over/2','properties':{'names':{'primary':'Un autre lieu'}},
                 'geometry':{'type':'Point','coordinates':[-4.1,5.3]}}]}),encoding='utf-8')
            report=compare(db,overture)
            self.assertEqual(report['probable_exact_name_within_100m'],1)
            self.assertEqual(report['with_freeform_address'],1)
            self.assertEqual(report['probable_matches_with_candidate_address'],1)
            self.assertEqual(report['examples_for_manual_review'][0]['osm_source_id'],'node/42')
            self.assertIn('Rue A',render(report))
            with self.assertRaises(ValueError):build(pbf,db)
