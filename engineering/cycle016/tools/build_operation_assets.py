"""Original low-poly 3D reference assets, no external art. +Y up, -Z forward."""
from pathlib import Path
import json
import math
import numpy as np
import trimesh
from trimesh.visual.material import PBRMaterial
from tools.build_ark_assets import hull_mesh,box,shifted,cyl
COLORS={'hull':((88,113,143,255),.75,.4,(0,0,0)), 'armor':((29,41,57,255),.65,.48,(0,0,0)), 'signal':((76,206,228,255),.2,.25,(.1,.65,.8)), 'trim':((182,140,68,255),.75,.43,(0,0,0))}

def cylinder_y(r,h,loc,sides=12):
    m=trimesh.creation.cylinder(radius=r,height=h,sections=sides)
    m.apply_transform(trimesh.transformations.rotation_matrix(math.pi/2,[1,0,0]));m.apply_translation(loc);return m

def scene_for(kind):
    groups={x:[] for x in COLORS}
    def add(c,m):groups[c].append(m)
    if kind=='observatory':
        add('hull',cylinder_y(1.45,3.8,[0,0,0],16));add('armor',cylinder_y(2.4,.28,[0,-.8,0],24));add('trim',cylinder_y(1.2,.2,[0,2.0,0],16))
        for i in range(8):
            a=i*math.tau/8
            m=box([1.0,.22,2.3],[0,-.8,3.0]);m.apply_transform(trimesh.transformations.rotation_matrix(a,[0,1,0]));add('hull',m)
            m=box([.65,.06,1.6],[0,-.66,3.0]);m.apply_transform(trimesh.transformations.rotation_matrix(a,[0,1,0]));add('signal',m)
        for sign in (-1,1):add('armor',box([.24,2.2,.24],[sign*1.1,2.5,0]));add('signal',box([.32,.15,.32],[sign*1.1,3.6,0]))
    else:
        scale={'scout':.72,'harvester':1.1,'warden':1.25}[kind]
        add('hull',hull_mesh([(-1.5,.4,.25),(-.9,.85,.45),(.7,.95,.48),(1.4,.65,.3)],8))
        for sign in (-1,1):
            add('armor',box([.48,.55,2.1],[sign*.95,-.23,0]))
            for z in (-.72,0,.72):add('trim',cyl(.22,.15,[sign*1.2,-.25,z],10))
            add('signal',box([.22,.13,.2],[sign*.56,.25,-1.05]))
        if kind=='harvester':
            add('armor',box([1.2,.65,1.25],[0,.65,.35]));add('trim',box([.85,.3,.45],[0,.9,-.35]));add('signal',box([.45,.07,.5],[0,1.02,.3]))
        elif kind=='warden':
            add('armor',cylinder_y(.57,.4,[0,.64,.04],12));add('hull',box([.29,.25,1.15],[0,.78,-.77]));add('signal',box([.4,.12,.27],[0,.92,.16]))
        else:
            add('armor',box([.65,.28,.8],[0,.54,-.22]));add('signal',box([.43,.14,.4],[0,.72,-.45]))
        for parts in groups.values():
            for mesh in parts:mesh.apply_scale(scale)
    scene=trimesh.Scene()
    for name,parts in groups.items():
        mesh=trimesh.util.concatenate(parts);mesh.fix_normals()
        rgba,metallic,roughness,emissive=COLORS[name]
        mat=PBRMaterial(name=name,baseColorFactor=np.asarray(rgba)/255.,metallicFactor=metallic,roughnessFactor=roughness,emissiveFactor=emissive)
        mesh.visual=trimesh.visual.TextureVisuals(uv=np.zeros((len(mesh.vertices),2)),material=mat)
        scene.add_geometry(mesh,node_name=kind+'_'+name,geom_name=name)
    return scene

def build(out=Path('godot_addon/pulsarark_visuals/assets')):
    out.mkdir(parents=True,exist_ok=True);records=[]
    for kind in ('observatory','scout','harvester','warden'):
        p=out/f'pa_{kind}.glb';p.write_bytes(scene_for(kind).export(file_type='glb'))
        s=trimesh.load(p,force='scene');assert all(np.isfinite(g.vertices).all() and g.area>0 and len(g.faces)>0 for g in s.geometry.values())
        records.append({'file':p.name,'triangles':sum(len(g.faces) for g in s.geometry.values()),'materials':len(s.geometry),'bytes':p.stat().st_size})
    (out/'operation_assets.json').write_text(json.dumps({'origin':'original procedural proxy geometry','limitations':['not production art','no rig','no authored UV atlas','Godot import unverified'],'assets':records},indent=2))
    return records
if __name__=='__main__':print(json.dumps(build(),indent=2))
