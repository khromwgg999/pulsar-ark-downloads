"""Original orbit-station proxy geometry. Four PBR surfaces per GLB, +Y up.
Requires numpy and trimesh only for regeneration; no external artwork.
"""
import json
from pathlib import Path
import math
import numpy as np
import trimesh
from trimesh.visual.material import PBRMaterial

ROOT=Path('godot_addon/pulsarark_visuals/assets')
COLORS={'hull':((112,133,156,255),.75,.39,(0.,0.,0.)),
        'armor':((31,42,60,255),.65,.5,(0.,0.,0.)),
        'trim':((174,137,83,255),.7,.35,(0.,0.,0.))}
SIGNALS={'observatory':((112,163,248,255),(.25,.5,.95)),
         'logistics_hub':((89,226,194,255),(.16,.85,.58)),
         'shipyard':((241,172,78,255),(.95,.44,.07))}

def box(extents,pos):
    m=trimesh.creation.box(extents=extents);m.apply_translation(pos);return m

def cyl(radius,height,pos,sections=12):
    m=trimesh.creation.cylinder(radius=radius,height=height,sections=sections)
    m.apply_transform(trimesh.transformations.rotation_matrix(math.pi/2,[1,0,0]));m.apply_translation(pos);return m

def torus(major,minor,y,segments=32,sections=6):
    vertices=[];faces=[]
    for i in range(segments):
        a=i*math.tau/segments
        for j in range(sections):
            b=j*math.tau/sections;r=major+minor*math.cos(b)
            vertices.append([r*math.cos(a),y+minor*math.sin(b),r*math.sin(a)])
    for i in range(segments):
        for j in range(sections):
            a=i*sections+j;b=((i+1)%segments)*sections+j;c=((i+1)%segments)*sections+(j+1)%sections;d=i*sections+(j+1)%sections
            faces.extend(((a,b,c),(a,c,d)))
    m=trimesh.Trimesh(vertices=vertices,faces=faces,process=False);m.fix_normals();return m

def rotate(m,a):
    m.apply_transform(trimesh.transformations.rotation_matrix(a,[0,1,0]));return m

def scene_for(kind):
    groups={k:[] for k in ('hull','armor','trim','signal')}
    def add(k,m):groups[k].append(m)
    if kind=='observatory':
        add('hull',cyl(1.05,3.8,(0,0,0),16));add('armor',cyl(1.4,.4,(0,-1.3,0),16));add('trim',torus(2.6,.18,-.8));add('signal',torus(2.6,.075,-.57))
        add('hull',cyl(1.6,.35,(0,1.9,0),24));add('armor',cyl(.7,1.0,(0,2.4,0)));add('signal',cyl(.48,.16,(0,2.95,0),16))
        for i in range(4):
            a=i*math.pi/2
            add('hull',rotate(box((.35,.35,1.7),(0,-.8,1.8)),a));add('armor',rotate(box((1.3,.14,2.4),(0,-.8,4)),a));add('signal',rotate(box((1,.055,2),(0,-.7,4)),a))
        for i in range(6):
            a=i*math.tau/6;add('trim',rotate(box((.22,.7,.25),(0,1.5,1.4)),a))
    elif kind=='logistics_hub':
        add('hull',cyl(1.3,2.0,(0,0,0),16));add('armor',cyl(1.6,.25,(0,1.1,0),16));add('signal',torus(1.25,.075,1.3,24))
        for i in range(6):
            a=i*math.tau/6
            add('trim',rotate(box((.45,.42,2.1),(0,0,2.25)),a));add('hull',rotate(box((1.15,1.4,2.35),(0,0,4.0)),a));add('armor',rotate(box((1.2,.23,2.5),(0,.7,4.0)),a));add('signal',rotate(box((.75,.065,.75),(0,.85,4.4)),a))
            for z in (3.3,4.05,4.8):add('trim',rotate(box((1.2,.07,.07),(0,.84,z)),a))
    elif kind=='shipyard':
        # Open docking bay with paired segmented girders: different silhouette.
        for sign in (-1,1):
            x=sign*2.7
            add('hull',box((1.15,.85,9.0),(x,-.4,0)));add('armor',box((1.25,.36,9.2),(x,.15,0)))
            for z in (-3.5,-1.15,1.15,3.5):
                add('trim',box((.46,2.7,.5),(x,1.4,z)));add('hull',box((1.6,.42,.55),(sign*2.05,2.8,z)));add('signal',box((.12,.14,.6),(sign*1.22,2.85,z)))
            for z in (-3.8,3.8):add('armor',box((1.7,1.35,1.35),(sign*3.1,-.35,z)))
            add('signal',box((.15,.055,7.5),(sign*2.14,.36,0)))
        add('hull',box((5.5,.7,1.1),(0,-.7,4.0)));add('armor',box((2,1.2,1.4),(0,.3,4.0)));add('trim',box((5.4,.35,.55),(0,2.85,3.5)));add('signal',box((1.5,.06,.65),(0,.94,4.0)))
    else:raise ValueError('unknown station')
    scene=trimesh.Scene()
    for name,parts in groups.items():
        mesh=trimesh.util.concatenate(parts);mesh.fix_normals()
        if name=='signal':rgba,emission=SIGNALS[kind];metal,rough=.15,.25
        else:rgba,metal,rough,emission=COLORS[name]
        mat=PBRMaterial(name=name,baseColorFactor=np.asarray(rgba)/255.,metallicFactor=metal,roughnessFactor=rough,emissiveFactor=emission,doubleSided=False)
        mesh.visual=trimesh.visual.TextureVisuals(uv=np.zeros((len(mesh.vertices),2)),material=mat)
        scene.add_geometry(mesh,node_name=kind+'_'+name,geom_name=name)
    return scene

def build(out=ROOT):
    out.mkdir(parents=True,exist_ok=True);records=[]
    for kind in SIGNALS:
        p=out/f'pa_station_{kind}.glb';p.write_bytes(scene_for(kind).export(file_type='glb'))
        s=trimesh.load(p,force='scene');assert all(np.isfinite(g.vertices).all() and g.area>0 and len(g.faces)>0 for g in s.geometry.values())
        records.append({'file':p.name,'triangles':sum(len(g.faces) for g in s.geometry.values()),'materials':len(s.geometry),'bytes':p.stat().st_size})
    (out/'station_assets.json').write_text(json.dumps({'origin':'original procedural reference meshes','limitations':['proxy art, no authored UV atlas','Godot import and mobile performance unverified'],'assets':records},indent=2)+'\n')
    return records

if __name__=='__main__':print(json.dumps(build(),indent=2))
