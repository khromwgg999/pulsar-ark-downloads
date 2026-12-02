"""Actual GLB buffers, faction geometry, material maps and source reproducibility."""
from hashlib import sha256
import json
from pathlib import Path
import struct
import tempfile
import unittest

import numpy as np
from PIL import Image

from tools import build_surface_assets as generator


ASSETS=Path(__file__).resolve().parents[1]/'godot_addon/pulsarark_visuals/assets/worlds'


def load_glb(path):
    raw=path.read_bytes()
    magic,version,length=struct.unpack_from('<III',raw)
    if (magic,version,length)!=(0x46546c67,2,len(raw)):
        raise ValueError('invalid GLB header')
    json_length,json_type=struct.unpack_from('<II',raw,12)
    if json_type!=0x4e4f534a or json_length%4:
        raise ValueError('invalid JSON chunk')
    data=json.loads(raw[20:20+json_length])
    offset=20+json_length
    binary_length,binary_type=struct.unpack_from('<II',raw,offset)
    if binary_type!=0x004e4942 or offset+8+binary_length!=len(raw):
        raise ValueError('invalid BIN chunk')
    return data,raw[offset+8:]


def floats(document,binary,index):
    accessor=document['accessors'][index]
    if accessor['componentType']!=5126:
        raise ValueError('expected float attribute')
    width={'VEC2':2,'VEC3':3}[accessor['type']]
    view=document['bufferViews'][accessor['bufferView']]
    offset=view.get('byteOffset',0)+accessor.get('byteOffset',0)
    byte_count=accessor['count']*width*4
    if offset<0 or byte_count>view['byteLength'] or offset+byte_count>len(binary):
        raise ValueError('attribute exceeds buffer')
    return np.frombuffer(binary,dtype='<f4',count=accessor['count']*width,offset=offset).reshape((-1,width))


class SurfaceAssets024Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest=json.loads((ASSETS/'surface_assets.json').read_text())

    def test_complete_roster_and_original_source_manifest(self):
        manifest=self.manifest
        self.assertEqual(manifest['factions'],list(generator.FACTIONS))
        self.assertEqual(manifest['roles'],list(generator.ROLES))
        pairs={(row.get('faction'),row.get('role')) for row in manifest['assets'] if 'faction' in row}
        self.assertEqual(pairs,{(f,r) for f in generator.FACTIONS for r in generator.ROLES})
        self.assertEqual({row['kind'] for row in manifest['assets'] if 'kind' in row},set(generator.PROPS))
        self.assertEqual(len(manifest['assets']),50)
        self.assertEqual(manifest['source_sha256'],sha256(Path(generator.__file__).read_bytes()).hexdigest())
        self.assertIn('project-original',manifest['license'])
        self.assertTrue(any('LOD0 only' in value for value in manifest['limitations']))

    def test_real_glb_structure_finite_geometry_and_consistent_triangle_normals(self):
        for row in self.manifest['assets']:
            with self.subTest(asset=row['file']):
                path=ASSETS/row['file']
                self.assertEqual(sha256(path.read_bytes()).hexdigest(),row['sha256'])
                document,binary=load_glb(path)
                self.assertEqual(document['asset']['version'],'2.0')
                self.assertEqual(document['buffers'][0]['byteLength'],len(binary))
                self.assertEqual(document['scenes'][0]['nodes'],[0])
                self.assertEqual(document['nodes'][0]['mesh'],0)
                self.assertNotIn('matrix',document['nodes'][0])
                self.assertNotIn('scale',document['nodes'][0])
                self.assertFalse(document['extras']['rigged'])
                triangles=0
                for primitive in document['meshes'][0]['primitives']:
                    position=floats(document,binary,primitive['attributes']['POSITION'])
                    normal=floats(document,binary,primitive['attributes']['NORMAL'])
                    uv=floats(document,binary,primitive['attributes']['TEXCOORD_0'])
                    self.assertTrue(np.isfinite(position).all() and np.isfinite(normal).all() and np.isfinite(uv).all())
                    self.assertEqual(len(position)%3,0)
                    self.assertEqual(len(position),len(normal))
                    self.assertEqual(len(position),len(uv))
                    self.assertTrue(np.allclose(np.linalg.norm(normal,axis=1),1,atol=1e-5))
                    faces=position.reshape((-1,3,3))
                    winding=np.cross(faces[:,1]-faces[:,0],faces[:,2]-faces[:,0])
                    self.assertTrue((np.sum(winding*normal[::3],axis=1)>1e-10).all())
                    self.assertEqual(primitive['mode'],4)
                    self.assertLess(primitive['material'],len(document['materials']))
                    triangles+=len(position)//3
                self.assertEqual(triangles,row['triangles'])
                self.assertLessEqual(triangles,3000)

    def test_cell_bounds_bottom_pivot_and_scaled_props_stay_inside_their_cell(self):
        for row in self.manifest['assets']:
            with self.subTest(asset=row['file']):
                document,binary=load_glb(ASSETS/row['file'])
                points=np.concatenate([floats(document,binary,p['attributes']['POSITION']) for p in document['meshes'][0]['primitives']])
                low=points.min(axis=0);high=points.max(axis=0)
                self.assertTrue(np.allclose(low,row['bounds']['min'],atol=1e-6))
                self.assertTrue(np.allclose(high,row['bounds']['max'],atol=1e-6))
                self.assertAlmostEqual(float(low[1]),0,places=6)
                self.assertAlmostEqual(float(low[0]+high[0]),0,places=6)
                self.assertAlmostEqual(float(low[2]+high[2]),0,places=6)
                width,depth=row['footprint']
                self.assertLess(float(high[0]-low[0]),width)
                self.assertLess(float(high[2]-low[2]),depth)
                if 'kind' in row:
                    self.assertLessEqual(float(high[0]-low[0])*1.2,.961)
                    self.assertLessEqual(float(high[2]-low[2])*1.2,.961)

    def test_each_role_has_five_different_geometries_not_just_palette_swaps(self):
        for role in generator.ROLES:
            rows=[r for r in self.manifest['assets'] if r.get('role')==role]
            self.assertEqual(len({r['geometry_sha256'] for r in rows}),5,role)
        for faction in generator.FACTIONS:
            rows=[r for r in self.manifest['assets'] if r.get('faction')==faction]
            self.assertEqual(len({r['geometry_sha256'] for r in rows}),8,faction)

    def test_material_channels_and_foliage_wind_names_are_explicit(self):
        for row in self.manifest['assets']:
            document,_=load_glb(ASSETS/row['file'])
            for material in document['materials']:
                pbr=material['pbrMetallicRoughness']
                self.assertTrue(all(0<=n<=1 for n in pbr['baseColorFactor']))
                self.assertEqual(pbr['baseColorFactor'][3],1)
                self.assertTrue(0<=pbr['roughnessFactor']<=1)
                self.assertTrue(0<=pbr['metallicFactor']<=1)
                self.assertNotIn('alphaMode',material)
            if row.get('kind') in ('tree_broadleaf','tree_conifer'):
                self.assertIn('bark_trunk',row['materials'])
                self.assertTrue(any(name.startswith('foliage_') for name in row['materials']))
            if row.get('kind')=='shrub':
                self.assertTrue(all(name.startswith('foliage_') for name in row['materials']))

    def test_actual_pbr_texture_pixels_dimensions_channels_and_tile_edges(self):
        textures=self.manifest['textures']
        self.assertEqual(len(textures),30)
        self.assertEqual({(t['surface'],t['channel']) for t in textures},
                         {(s,c) for s in generator.SURFACES for c in ('albedo','normal','orm')})
        for row in textures:
            with self.subTest(texture=row['file']):
                path=ASSETS/row['file']
                self.assertEqual(sha256(path.read_bytes()).hexdigest(),row['sha256'])
                with Image.open(path) as image:
                    self.assertEqual(image.size,(512,512))
                    self.assertEqual(image.mode,'RGB')
                    pixels=np.asarray(image)
                self.assertTrue(np.array_equal(pixels[0],pixels[-1]))
                self.assertTrue(np.array_equal(pixels[:,0],pixels[:,-1]))
                self.assertGreater(int(pixels.max())-int(pixels.min()),15)
                if row['channel']=='normal':
                    vectors=pixels.astype(float)/255*2-1
                    self.assertTrue(np.allclose(np.linalg.norm(vectors,axis=2),1,atol=.012))
                    self.assertTrue((pixels[:,:,2]>=128).all())
                if row['channel']=='orm':
                    self.assertTrue((pixels[:,:,0]>180).all())
                    if row['surface']=='metal':self.assertTrue((pixels[:,:,2]>180).all())
                    else:self.assertTrue((pixels[:,:,2]<10).all())

    def test_rebuilding_representative_models_produces_identical_binary(self):
        with tempfile.TemporaryDirectory() as temporary:
            for faction,role in (('ark','scout'),('meridian','factory'),('concord','generator'),('mycel','warden')):
                with self.subTest(faction=faction,role=role):
                    geometry=generator.building(faction,role) if role in generator.FOOTPRINTS else generator.vehicle(faction,role)
                    destination=Path(temporary)/(faction+'_'+role+'.glb')
                    generator.export_glb(geometry,destination,faction+'_'+role,generator.material_specs(faction))
                    self.assertEqual(destination.read_bytes(),(ASSETS/faction/(role+'.glb')).read_bytes())


if __name__=='__main__':unittest.main()
