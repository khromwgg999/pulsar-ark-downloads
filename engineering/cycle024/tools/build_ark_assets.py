"""Original procedural ARK-01 prototype, metres, +Y up, -Z forward.
Dependencies: numpy, trimesh, Pillow. No external models or images.
"""
from pathlib import Path
import json
import math
import numpy as np
import trimesh
from trimesh.visual.material import PBRMaterial
from PIL import Image

MATERIALS = {
    'hull': ((100,124,148,255), 0.75, 0.35, (0,0,0)),
    'armor': ((38,49,66,255), 0.7, 0.47, (0,0,0)),
    'trim': ((184,151,92,255), 0.8, 0.32, (0,0,0)),
    'glass': ((15,56,86,255), 0.25, 0.19, (0.008,0.08,0.15)),
    'engine': ((76,170,219,255), 0.1, 0.25, (0.12,0.68,1.0)),
}


def hull_mesh(sections, sides):
    # Rings ordered from bow to stern. Each section is (z, half-width, half-height).
    vertices=[]
    for z,rx,ry in sections:
        for k in range(sides):
            angle=(k+0.5)*2*math.pi/sides
            vertices.append([rx*math.cos(angle),ry*math.sin(angle),z])
    faces=[]
    for n in range(len(sections)-1):
        for i in range(sides):
            a=n*sides+i; b=n*sides+(i+1)%sides; c=b+sides; d=a+sides
            faces.extend([(a,b,c),(a,c,d)])
    # Convex end caps.
    for i in range(1,sides-1):
        faces.extend([(0,i+1,i),((len(sections)-1)*sides,(len(sections)-1)*sides+i,(len(sections)-1)*sides+i+1)])
    mesh=trimesh.Trimesh(vertices=vertices,faces=faces,process=True)
    mesh.fix_normals()
    return mesh


def box(size,loc):
    m=trimesh.creation.box(extents=size); m.apply_translation(loc); return m


def cyl(radius,height,loc,sides):
    m=trimesh.creation.cylinder(radius=radius,height=height,sections=sides)
    m.apply_translation(loc); return m


def shifted(mesh,xyz):
    mesh.apply_translation(xyz); return mesh


def generate_ark(detail):
    groups={k:[] for k in MATERIALS}
    add=lambda material,mesh:groups[material].append(mesh)
    n=12 if detail=='LOD0' else 6
    add('hull',hull_mesh([(-63,0.7,0.7),(-53,7,3.8),(-34,13,7.0),(-8,15.5,8.0),(24,17,8.5),(48,11,6),(62,8,4.5)],n))
    add('armor',shifted(hull_mesh([(-41,5,1.6),(-25,10,3.6),(12,11,3.9),(32,8,2.1)],n),[0,6.8,0]))
    add('glass',shifted(hull_mesh([(-43,2.2,0.4),(-36,4,1.5),(-30,4.7,1.1)],n),[0,8.1,0]))
    add('trim',box([1.2,0.8,50],[0,9.5,4]))
    for sign in (-1,1):
        add('armor',box([12,3,41],[sign*19,0,12]))
        add('hull',shifted(hull_mesh([(-17,2,2),(2,5.5,4.5),(40,5.5,4.5),(64,3.8,3.8)],n),[sign*26,-0.5,0]))
        add('trim',box([0.85,0.65,33],[sign*26,4.0,21]))
        add('armor',cyl(4.0,3.6,[sign*26,-0.5,64],n))
        add('engine',cyl(2.85,0.4,[sign*26,-0.5,66],n))
        for z in (-3,12,27):
            add('armor',box([3.5,2.8,8.0],[sign*17,4.2,z]))
        if detail=='LOD0':
            for i,z in enumerate(range(-30,49,6)):
                add('armor',box([3.0,0.38,4.5],[sign*7.6,8.0 if z<28 else 6.5,z]))
                add('glass',box([1.7,0.18,1.6],[sign*7.6,8.25 if z<28 else 6.75,z]))
                add('trim',box([0.4,0.25,2.4],[sign*11.5,6.6,z]))
            for z in (5,19,33):
                add('hull',cyl(1.7,4.0,[sign*26,2.6,z],n))
    add('armor',cyl(4.0,4,[0,0,63],n))
    add('engine',cyl(3.0,0.4,[0,0,65.2],n))
    scene=trimesh.Scene()
    for name,parts in groups.items():
        mesh=trimesh.util.concatenate(parts)
        rgba,metallic,roughness,emissive=MATERIALS[name]
        mat=PBRMaterial(name=name,baseColorFactor=np.asarray(rgba)/255.0,metallicFactor=metallic,roughnessFactor=roughness,emissiveFactor=emissive)
        mesh.visual=trimesh.visual.TextureVisuals(uv=np.zeros((len(mesh.vertices),2)),material=mat)
        scene.add_geometry(mesh,node_name='ARK01_'+name,geom_name=name)
    return scene


def generate_nebula(size=512):
    # Fractal tiled-noise layers expanded smoothly; RGBA masks, no borrowed imagery.
    rng=np.random.default_rng(20261201)
    field=np.zeros((size,size),dtype=float)
    detail=np.zeros_like(field)
    for octave,grid in enumerate((5,11,23,47,95)):
        v=rng.integers(0,256,(grid,grid),dtype=np.uint8)
        resized=np.asarray(Image.fromarray(v).resize((size,size),Image.Resampling.BICUBIC))/255.0
        field+=resized*(0.52**octave)
        detail+=np.roll(resized,17*(octave+1),axis=1)*(0.65**octave)
    def norm(a): return (a-a.min())/max(a.max()-a.min(),1e-8)
    d=norm(field); c=norm(detail)
    y,x=np.mgrid[-1:1:complex(0,size),-1:1:complex(0,size)]
    mask=np.clip((1-(x*x+y*y))*2.2,0,1)
    alpha=np.clip((d-0.18)/0.67,0,1)**1.5*mask
    pixels=np.stack([d,c,0.25+0.5*c,alpha],axis=-1)
    return Image.fromarray(np.uint8(np.clip(pixels,0,1)*255),'RGBA')


def build(out):
    out=Path(out); out.mkdir(parents=True,exist_ok=True)
    report={'asset':'ARK-01 experimental original','units':'metres','orientation':'+Y up, -Z bow','meshes':[],'limitations':['proxy not production art','no rig','no authored UV atlas','no engine import test','LOD switch requires integration']}
    for lod in ('LOD0','LOD1'):
        scene=generate_ark(lod)
        path=out/f'ark_01_{lod.lower()}.glb'; path.write_bytes(scene.export(file_type='glb'))
        imported=trimesh.load(path,force='scene')
        count=sum(len(g.faces) for g in imported.geometry.values())
        assert len(imported.geometry)==len(MATERIALS)
        assert all(np.isfinite(g.vertices).all() and len(g.faces)>0 and g.area>0 for g in imported.geometry.values())
        report['meshes'].append({'file':path.name,'triangles':count,'mesh_groups':len(imported.geometry),'bounds_m':imported.bounds.tolist(),'bytes':path.stat().st_size})
    assert report['meshes'][1]['triangles']<report['meshes'][0]['triangles']
    path=out/'nebula_mask.png'; generate_nebula().save(path)
    assert Image.open(path).size==(512,512)
    report['nebula']={'file':path.name,'width':512,'height':512,'channels':'RGBA','bytes':path.stat().st_size}
    (out/'asset_manifest.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    return report

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(); p.add_argument('--out',type=Path,default=Path('godot_addon/pulsarark_visuals/assets')); args=p.parse_args()
    print(json.dumps(build(args.out),indent=2))
