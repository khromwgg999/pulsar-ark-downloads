import json
from pathlib import Path
import re
import threading
import unittest
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from tools.operation_demo import PreviewServer,DemoSession
from pulsarark_lab.celestial_profiles import PROFILES,profile_for
from dataclasses import asdict
from test_visual_artifacts import glb_json,ADDON

class PreviewTests(unittest.TestCase):
    def test_roundtrip(self):
        s=DemoSession();server=PreviewServer(0,'fixture-test-token',s)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            url='http://127.0.0.1:'+str(server.server_port)
            def call(path,payload=None,token='fixture-test-token'):
                req=Request(url+path,data=None if payload is None else json.dumps(payload).encode(),headers={'X-Preview-Token':token,'Content-Type':'application/json'})
                with urlopen(req,timeout=3) as r:return json.load(r)
            with self.assertRaises(HTTPError) as err:call('/state',token='invalid')
            self.assertEqual(err.exception.code,403);self.assertEqual(len(call('/state')['entities']),1)
            r=call('/action',{'action':'build','kind':'generator','pos':[2,1]});self.assertEqual(r['credits'],220)
            with self.assertRaises(HTTPError) as err:call('/action',{'action':'build','kind':'hq','pos':[2,2]})
            self.assertEqual(err.exception.code,400)
            self.assertEqual(call('/state')['credits'],220)
        finally:
            server.shutdown();thread.join(timeout=3);server.server_close()
    def test_assets(self):
        data=json.loads((ADDON/'assets/operation_assets.json').read_text());self.assertEqual(len(data['assets']),4)
        for a in data['assets']:
            p=ADDON/'assets'/a['file'];j=glb_json(p);self.assertEqual(len(j['materials']),4);self.assertEqual(p.stat().st_size,a['bytes'])
            self.assertEqual(sum(j['accessors'][prim['indices']]['count']//3 for mesh in j['meshes'] for prim in mesh['primitives']),a['triangles'])
    def test_all_references(self):
        for path in list(ADDON.glob('*.gd'))+list(ADDON.glob('*.tscn')):
            for target in re.findall(r'res://addons/pulsarark_visuals/([^"\n]+)',path.read_text()):
                if target.endswith(('.gd','.gdshader','.json','.glb','.png','.tscn')):self.assertTrue((ADDON/target).is_file(),target)
    def test_material_fixture(self):
        expected=[asdict(profile_for('gallery-'+f,f)) for f in PROFILES]
        self.assertEqual(json.loads((ADDON/'celestial_examples.json').read_text()),json.loads(json.dumps(expected)))
