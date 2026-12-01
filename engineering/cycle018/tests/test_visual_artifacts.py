"""Static source/GLB/package checks. These are not Godot compilation/render tests."""
import json
import re
import struct
import unittest
from pathlib import Path
from pulsarark_lab.universe import export_galaxy
ROOT=Path(__file__).resolve().parents[1]
ADDON=ROOT/'godot_addon/pulsarark_visuals'


def glb_json(path):
    data=path.read_bytes()
    magic,version,length=struct.unpack_from('<4sII',data)
    if magic!=b'glTF' or version!=2 or length!=len(data): raise ValueError('invalid GLB header')
    n,kind=struct.unpack_from('<I4s',data,12)
    if kind!=b'JSON' or n%4 or 20+n>len(data): raise ValueError('invalid GLB JSON chunk')
    out=json.loads(data[20:20+n])
    m,binary=struct.unpack_from('<I4s',data,20+n)
    if binary!=b'BIN\x00' or m%4 or 28+n+m!=len(data): raise ValueError('invalid GLB buffer')
    return out

class VisualArtifactTests(unittest.TestCase):
    def test_lod_structure(self):
        counts=[]
        for name in ('ark_01_lod0.glb','ark_01_lod1.glb'):
            j=glb_json(ADDON/'assets'/name)
            self.assertEqual(len(j['meshes']),5); self.assertEqual(len(j['materials']),5)
            tris=0
            for mesh in j['meshes']:
                for prim in mesh['primitives']:
                    self.assertEqual(prim.get('mode',4),4)
                    self.assertIn('POSITION',prim['attributes'])
                    self.assertIn('material',prim)
                    accessor=j['accessors'][prim['indices']]
                    self.assertEqual(accessor['count']%3,0)
                    tris+=accessor['count']//3
            counts.append(tris)
        self.assertEqual(counts,[2224,520])
    def test_manifest(self):
        m=json.loads((ADDON/'assets/asset_manifest.json').read_text())
        for a in m['meshes']+[m['nebula']]:
            self.assertEqual((ADDON/'assets'/a['file']).stat().st_size,a['bytes'])
    def test_png(self):
        data=(ADDON/'assets/nebula_mask.png').read_bytes()
        self.assertEqual(data[:8],b'\x89PNG\r\n\x1a\n')
        self.assertEqual(struct.unpack_from('>II',data,16),(512,512)); self.assertEqual(data[25],6)
    def test_scene_resource_paths(self):
        for scene in ADDON.glob('*.tscn'):
            paths=re.findall(r'path="res://addons/pulsarark_visuals/([^\"]+)"',scene.read_text())
            self.assertTrue(paths)
            for path in paths: self.assertTrue((ADDON/path).is_file(),path)
    def test_catalog(self):
        actual=json.loads((ADDON/'demo_galaxy.json').read_text())
        expected=export_galaxy('PulsarArk-Preview-003',300)
        for s in expected['systems']: s.pop('planets')
        self.assertEqual(actual,json.loads(json.dumps(expected)))
    def test_shader_count(self): self.assertEqual(len(list(ADDON.glob('*.gdshader'))),9)

    def test_station_assets(self):
        manifest=json.loads((ADDON/'assets'/'station_assets.json').read_text())
        self.assertEqual(len(manifest['assets']),3)
        counts=[]
        for entry in manifest['assets']:
            path=ADDON/'assets'/entry['file'];j=glb_json(path)
            self.assertEqual(path.stat().st_size,entry['bytes'])
            self.assertEqual(len(j['materials']),4)
            tris=sum(j['accessors'][prim['indices']]['count']//3 for mesh in j['meshes'] for prim in mesh['primitives'])
            self.assertEqual(tris,entry['triangles']);self.assertLess(tris,1500);counts.append(tris)
        self.assertEqual(len(set(counts)),3)
