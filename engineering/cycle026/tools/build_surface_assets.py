"""Original deterministic faction geometry and seamless PBR surfaces for RTS024.

Run from the engineering packet: python3 -m tools.build_surface_assets
Requires numpy and Pillow for texture synthesis; GLB writing uses the standard
library. No game assets, downloaded meshes, generative images, or closed code.
Coordinates are +Y up, -Z forward, centre-bottom pivot, in battlefield cells.
This is procedural development art; no rig, animation or device-performance claim.
"""
from collections import defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import struct

import numpy as np
from PIL import Image


VERSION = 1
ROOT = Path(__file__).resolve().parents[1]
DESTINATION = ROOT / 'godot_addon/pulsarark_visuals/assets/worlds'
FACTIONS = ('ark', 'meridian', 'concord', 'frontier', 'mycel')
ROLES = ('hq', 'generator', 'refinery', 'factory', 'scout', 'rover', 'harvester', 'warden')
PROPS = ('tree_broadleaf', 'tree_conifer', 'shrub', 'boulder', 'basalt_spire',
         'ice_spire', 'container', 'antenna', 'ruin', 'habitat')
SURFACES = ('grass', 'soil', 'sand', 'basalt', 'ice', 'concrete', 'metal', 'regolith', 'water', 'lava')
FOOTPRINTS = {'hq': (2, 2), 'generator': (1, 1), 'refinery': (2, 2), 'factory': (3, 2)}
PALETTES = {
    'ark': ((192, 204, 206), (29, 47, 66), (113, 133, 149), (47, 204, 226)),
    'meridian': ((55, 58, 66), (72, 24, 35), (171, 130, 62), (235, 79, 53)),
    'concord': ((216, 218, 224), (41, 43, 61), (126, 113, 160), (156, 104, 246)),
    'frontier': ((177, 127, 59), (34, 81, 83), (110, 127, 130), (87, 223, 191)),
    'mycel': ((37, 46, 43), (23, 29, 33), (111, 124, 64), (234, 105, 77)),
}


def add(a, b): return tuple(a[i] + b[i] for i in range(3))
def sub(a, b): return tuple(a[i] - b[i] for i in range(3))
def mul(a, n): return tuple(v * n for v in a)
def dot(a, b): return sum(a[i] * b[i] for i in range(3))
def cross(a, b): return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])
def normalized(a):
    length = math.sqrt(dot(a, a))
    return tuple(v / length for v in a) if length > 1e-12 else (0., 1., 0.)


class Geometry:
    def __init__(self):
        self.groups = defaultdict(list)

    def face(self, vertices, material, outward=None):
        vertices = [tuple(float(x) for x in point) for point in vertices]
        if outward is not None and dot(cross(sub(vertices[1], vertices[0]), sub(vertices[2], vertices[0])), outward) < 0:
            vertices.reverse()
        for index in range(1, len(vertices)-1):
            triangle = (vertices[0], vertices[index], vertices[index+1])
            if dot(cross(sub(triangle[1], triangle[0]), sub(triangle[2], triangle[0])),
                   cross(sub(triangle[1], triangle[0]), sub(triangle[2], triangle[0]))) > 1e-16:
                self.groups[material].append(triangle)

    def box(self, size, center, material='hull', bevel=.012, yaw=0):
        half = [float(value) / 2 for value in size]
        bevel = max(0, min(bevel, min(half) * .45))
        def transform(v):
            x, y, z = v
            return (center[0]+math.cos(yaw)*x+math.sin(yaw)*z, center[1]+y,
                    center[2]-math.sin(yaw)*x+math.cos(yaw)*z)
        def face(points):
            outward = tuple(sum(v[i] for v in points) for i in range(3))
            if dot(cross(sub(points[1], points[0]), sub(points[2], points[0])), outward) < 0:
                points.reverse()
            self.face([transform(p) for p in points], material)
        for axis in range(3):
            other = [i for i in range(3) if i != axis]
            for sign in (-1, 1):
                points=[]
                for a,b in ((-1,-1),(1,-1),(1,1),(-1,1)):
                    point=[0.,0.,0.]
                    point[axis]=sign*half[axis]
                    point[other[0]]=a*(half[other[0]]-bevel)
                    point[other[1]]=b*(half[other[1]]-bevel)
                    points.append(tuple(point))
                face(points)
        if bevel:
            for a,b in ((0,1),(0,2),(1,2)):
                c=3-a-b
                for sa in (-1,1):
                    for sb in (-1,1):
                        points=[]
                        for edge,sc in ((0,-1),(1,-1),(1,1),(0,1)):
                            point=[0.,0.,0.]
                            point[a]=sa*(half[a]-(bevel if edge else 0))
                            point[b]=sb*(half[b]-(0 if edge else bevel))
                            point[c]=sc*(half[c]-bevel)
                            points.append(tuple(point))
                        face(points)
            for sx in (-1,1):
                for sy in (-1,1):
                    for sz in (-1,1):
                        signs=(sx,sy,sz)
                        face([tuple(signs[a]*(half[a]-(0 if a==axis else bevel)) for a in range(3)) for axis in range(3)])

    def cylinder(self, a, b, radius, material='trim', sides=12, top_radius=None):
        direction=normalized(sub(b,a))
        u=normalized(cross(direction,(0.,1.,0.) if abs(direction[1])<.9 else (1.,0.,0.)))
        v=cross(direction,u)
        top_radius=radius if top_radius is None else top_radius
        rings=[]
        for center,r in ((a,radius),(b,top_radius)):
            rings.append([add(center,add(mul(u,math.cos(i*math.tau/sides)*r),mul(v,math.sin(i*math.tau/sides)*r))) for i in range(sides)])
        for i in range(sides):
            j=(i+1)%sides
            radial=add(mul(u,math.cos((i+.5)*math.tau/sides)),mul(v,math.sin((i+.5)*math.tau/sides)))
            self.face([rings[0][i],rings[0][j],rings[1][j],rings[1][i]],material,radial)
        if radius:self.face(rings[0],material,mul(direction,-1))
        if top_radius:self.face(rings[1],material,direction)

    def ellipsoid(self, center, radii, material='hull', segments=12, rings=6, twist=0):
        points=[]
        for latitude in range(rings+1):
            angle=math.pi*latitude/rings
            points.append([(
                center[0]+radii[0]*math.sin(angle)*math.cos(i*math.tau/segments+twist*math.sin(angle)),
                center[1]+radii[1]*math.cos(angle),
                center[2]+radii[2]*math.sin(angle)*math.sin(i*math.tau/segments+twist*math.sin(angle))) for i in range(segments)])
        for latitude in range(rings):
            for i in range(segments):
                j=(i+1)%segments
                p=[points[latitude][i],points[latitude+1][i],points[latitude+1][j],points[latitude][j]]
                self.face(p,material,sub(tuple(sum(v[a] for v in p)/4 for a in range(3)),center))

    def ring(self, center, radius, tube, material='trim', segments=16, cross_sections=5):
        points=[]
        for i in range(segments):
            a=i*math.tau/segments
            points.append([add(center,((radius+tube*math.cos(j*math.tau/cross_sections))*math.cos(a),
                          tube*math.sin(j*math.tau/cross_sections),
                          (radius+tube*math.cos(j*math.tau/cross_sections))*math.sin(a))) for j in range(cross_sections)])
        for i in range(segments):
            for j in range(cross_sections):
                face=[points[i][j],points[(i+1)%segments][j],points[(i+1)%segments][(j+1)%cross_sections],points[i][(j+1)%cross_sections]]
                angle=(i+.5)*math.tau/segments
                centreline=add(center,(radius*math.cos(angle),0,radius*math.sin(angle)))
                self.face(face,material,sub(tuple(sum(p[a] for p in face)/4 for a in range(3)),centreline))

    def wedge(self, size, center, material='hull'):
        w,h,d=[value*.5 for value in size]
        p=[(-w,-h,-d),(w,-h,-d),(w,-h,d),(-w,-h,d),
           (-w*.7,h,-d*.35),(w*.7,h,-d*.35),(w*.85,h,d*.75),(-w*.85,h,d*.75)]
        for ids in ((0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)):
            face=[p[i] for i in ids]
            outward=tuple(sum(v[a] for v in face)/len(face) for a in range(3))
            self.face([add(v,center) for v in face],material,outward)

    def normalize_bounds(self, width, depth):
        vertices=[p for group in self.groups.values() for triangle in group for p in triangle]
        mins=[min(p[a] for p in vertices) for a in range(3)]
        maxs=[max(p[a] for p in vertices) for a in range(3)]
        scale=min(1.,width/(maxs[0]-mins[0]),depth/(maxs[2]-mins[2]))
        center=((mins[0]+maxs[0])/2,mins[1],(mins[2]+maxs[2])/2)
        for key,triangles in self.groups.items():
            self.groups[key]=[tuple(mul(sub(p,center),scale) for p in tri) for tri in triangles]


def material_specs(faction=None):
    if faction:
        hull,dark,trim,signal=PALETTES[faction]
        return {
            'hull': (hull,.48,.44), 'dark': (dark,.45,.69),
            'trim': (trim,.82,.34), 'signal': (signal,.25,.30),
            'glass': ((29,61,78),.55,.20),
        }
    return {
        'hull': ((143,154,153),.5,.62), 'dark': ((37,47,54),.5,.75),
        'trim': ((139,125,86),.7,.50), 'signal': ((60,193,205),.2,.4),
        'foliage_leaf': ((74,109,58),0.,.9), 'foliage_shadow': ((39,70,47),0.,.95),
        'bark_trunk': ((91,66,46),0.,.96), 'stone': ((106,100,88),0.,.94),
        'basalt': ((49,56,62),.05,.83), 'ice': ((155,207,220),.05,.28),
        'glass': ((46,91,108),.5,.24),
    }


def vents(g, center, width=.3, count=5, material='dark'):
    for i in range(count):
        g.box((width,.018,.022),(center[0],center[1],center[2]+(i-(count-1)/2)*.035),material,0)


def wheels(g, x=.29, locations=(-.25,0,.25), radius=.095):
    for side in (-1,1):
        for z in locations:
            g.cylinder((side*(x-.035),radius,z),(side*(x+.055),radius,z),radius,'dark',12)
            g.cylinder((side*(x+.057),radius,z),(side*(x+.065),radius,z),radius*.48,'trim',8)


def chassis(g, faction, role):
    if faction=='ark':
        g.box((.48,.15,.70),(0,.22,0),'hull',.045)
        wheels(g,x=.26,locations=(-.24,0,.24),radius=.095)
        for sign in (-1,1):g.box((.075,.07,.64),(sign*.26,.26,0),'hull',.022)
    elif faction=='meridian':
        g.wedge((.53,.22,.71),(0,.24,0),'hull')
        for sign in (-1,1):
            g.box((.17,.17,.74),(sign*.29,.12,0),'dark',.045)
            for z in (-.24,-.08,.08,.24):
                g.cylinder((sign*.36,.12,z),(sign*.38,.12,z),.063,'trim',8)
            g.box((.13,.035,.69),(sign*.30,.23,0),'hull',.012)
            for z in (-.23,0,.23):
                g.box((.038,.10,.18),(sign*.386,.19,z),'hull',.012)
        g.wedge((.56,.10,.17),(0,.25,-.33),'trim')
    elif faction=='concord':
        g.ellipsoid((0,.25,0),(.26,.10,.32),'hull',12,5)
        for x in (-.28,.28):
            for z in (-.25,.25):
                g.cylinder((x,.07,z),(x,.15,z),.10,'dark',12)
                g.cylinder((x,.15,z),(x,.18,z),.09,'signal',12)
                g.cylinder((x,.18,z),(x*.62,.25,z*.62),.035,'trim',8)
        g.ring((0,.31,0),.18,.018,'trim',16,4)
    elif faction=='frontier':
        g.box((.47,.11,.72),(0,.21,0),'dark',.01)
        wheels(g,x=.27,locations=(-.28,-.10,.10,.28),radius=.078)
        for sign in (-1,1):
            g.box((.038,.05,.72),(sign*.22,.29,0),'trim',.005)
            g.cylinder((sign*.31,.27,-.30),(sign*.31,.27,.29),.023,'trim',8)
        g.box((.38,.12,.22),(0,.27,.23),'hull',.012)
    else:
        g.ellipsoid((0,.25,.02),(.27,.14,.35),'dark',12,6,.22)
        for i,z in enumerate((-.27,-.09,.12,.27)):
            for side in (-1,1):
                x=side*(.30 if i%2 else .34)
                g.cylinder((side*.16,.27,z),(x,.08,z-.045),.042,'trim',7,.025)
                g.box((.12,.055,.15),(x,.045,z-.045),'dark',.012,yaw=side*.2)
        for z in (-.19,.03,.24):
            g.ring((0,.31,z),.12,.018,'trim',10,4)


def vehicle(faction, role):
    g=Geometry();chassis(g,faction,role)
    if role=='scout':
        if faction=='ark':
            g.box((.30,.17,.32),(0,.37,-.11),'hull',.045)
            g.box((.23,.065,.12),(0,.43,-.23),'glass',.016)
            g.cylinder((.10,.44,.07),(.10,.63,.07),.012,'trim',6)
            g.box((.15,.04,.05),(.10,.63,.07),'signal',.01)
        elif faction=='meridian':
            g.wedge((.30,.18,.37),(0,.40,-.09),'hull')
            g.box((.20,.025,.045),(0,.46,-.23),'signal',0)
            g.cylinder((0,.43,-.15),(0,.43,-.40),.027,'trim',8)
        elif faction=='concord':
            g.cylinder((0,.30,0),(0,.48,0),.13,'hull',12,.08)
            g.ring((0,.48,0),.14,.023,'signal',14,4)
            for x in (-.11,.11):g.box((.035,.05,.22),(x,.37,-.21),'trim',.008)
        elif faction=='frontier':
            g.box((.29,.20,.28),(-.055,.38,-.12),'hull',.012)
            g.box((.20,.065,.018),(-.055,.43,-.265),'glass',0)
            g.cylinder((.15,.32,.10),(.15,.62,.10),.017,'trim',6)
            g.box((.21,.035,.13),(.12,.61,.10),'signal',.005)
        else:
            g.ellipsoid((-.055,.39,-.10),(.17,.13,.21),'hull',10,5,.35)
            g.ellipsoid((-.055,.40,-.27),(.12,.045,.045),'signal',10,4)
            for x in (-.13,.10):g.cylinder((x,.39,.03),(x+.05,.61,.12),.03,'trim',7,.008)
    elif role=='rover':
        if faction=='concord':
            g.cylinder((0,.32,0),(0,.46,0),.19,'hull',12,.15)
            for x in (-.09,.09):g.cylinder((x,.43,-.08),(x,.43,-.39),.025,'trim',8)
            g.ring((0,.48,0),.15,.018,'signal',16,4)
        elif faction=='mycel':
            g.ellipsoid((.035,.40,.01),(.20,.13,.22),'hull',12,6,.3)
            g.cylinder((.04,.44,-.09),(.01,.42,-.44),.042,'trim',8,.025)
            for z in (-.06,.05,.16):g.box((.28,.025,.033),(0,.48,z),'signal',.006,yaw=.16)
        else:
            g.cylinder((0,.31,.02),(0,.37,.02),.16,'trim',12)
            if faction=='meridian':g.wedge((.36,.16,.31),(0,.43,.015),'hull')
            else:g.box((.34,.15,.30),(0,.42,.015),'hull',.03 if faction=='ark' else .012)
            g.cylinder((0,.43,-.08),(0,.43,-.43),.032,'trim',10)
            g.box((.09,.055,.065),(.12,.51,.07),'signal',.008)
            vents(g,(-.09,.51,.07),.095,3)
    elif role=='harvester':
        if faction=='mycel':
            g.ellipsoid((0,.43,.13),(.22,.18,.23),'trim',12,6,.4)
            for x in (-.12,0,.12):g.cylinder((x,.30,-.23),(x*.9,.15,-.40),.035,'signal',7,.018)
        elif faction=='concord':
            g.cylinder((0,.32,.13),(0,.55,.13),.21,'hull',12,.16)
            g.ring((0,.47,.13),.20,.018,'signal',16,4)
            for x in (-.13,.13):g.cylinder((x,.28,-.18),(x,.17,-.39),.04,'trim',8)
        else:
            g.box((.39,.24,.38),(0,.40,.13),'hull',.025 if faction=='ark' else .009)
            for z in (.01,.13,.25):g.box((.41,.035,.027),(0,.43,z),'trim',.005)
            g.box((.36,.06,.12),(0,.12,-.37),'trim',.008)
            for x in (-.12,0,.12):g.cylinder((x,.12,-.38),(x,.10,-.46),.023,'dark',6)
        g.box((.19,.025,.18),(0,.56,.12),'signal',.008)
    else:
        if faction=='concord':
            g.ring((0,.41,.03),.23,.045,'hull',16,6)
            g.cylinder((0,.33,.05),(0,.46,-.12),.09,'trim',12,.06)
            for x in (-.07,.07):g.box((.045,.045,.35),(x,.48,-.19),'signal',.01)
        elif faction=='mycel':
            g.ellipsoid((0,.40,.06),(.24,.16,.24),'hull',12,6,.2)
            g.cylinder((.02,.44,-.02),(-.025,.54,-.42),.072,'trim',10,.045)
            for i in range(4):g.ring((0,.41+i*.025,.07),.17+i*.006,.014,'signal',12,4)
        else:
            g.box((.40,.18,.40),(0,.41,.10),'hull',.028 if faction=='ark' else .012)
            g.cylinder((0,.44,.03),(0,.55,-.42),.055,'trim',12,.039)
            for sign in (-1,1):
                g.box((.085,.15,.32),(sign*.23,.39,.11),'dark',.008)
                for z in (0,.09,.18):g.box((.10,.025,.035),(sign*.23,.49,z),'trim',0)
            if faction=='frontier':
                for x in (-.21,.21):g.cylinder((x,.31,.25),(x,.57,.25),.017,'trim',6)
    for sign in (-1,1):
        g.box((.058,.024,.028),(sign*.20,.29,-.33),'signal',.004)
    g.normalize_bounds(.90,.90)
    return g


def foundation(g,faction,role):
    w,d=FOOTPRINTS[role]
    g.box((w-.18,.10,d-.18),(0,.05,0),'dark',.025)
    if faction=='ark':
        for side in (-1,1):g.box((.09,.11,d-.26),(side*(w*.5-.12),.12,0),'hull',.018)
    elif faction=='meridian':
        for x in (-1,1):
            for z in (-1,1):g.wedge((.23,.28,.26),(x*(w*.5-.19),.20,z*(d*.5-.19)),'hull')
    elif faction=='concord':
        for x in (-1,1):
            for z in (-1,1):g.cylinder((x*(w*.5-.21),.1,z*(d*.5-.21)),(x*(w*.5-.21),.25,z*(d*.5-.21)),.12,'hull',12)
    elif faction=='frontier':
        for side in (-1,1):g.box((.055,.10,d-.18),(side*(w*.5-.14),.12,0),'trim',0)
    else:
        for i in range(5):
            angle=i*math.tau/5
            g.cylinder((math.cos(angle)*w*.16,.27,math.sin(angle)*d*.16),(math.cos(angle)*w*.38,.13,math.sin(angle)*d*.38),.055,'trim',7,.025)


def building(faction,role):
    g=Geometry();foundation(g,faction,role)
    w,d=FOOTPRINTS[role]
    if role=='hq':
        if faction=='ark':
            g.box((1.04,.55,.95),(0,.39,.07),'hull',.10)
            for x in (-.62,.62):g.box((.29,.35,1.15),(x,.29,.08),'hull',.07)
            g.ellipsoid((0,.72,.12),(.39,.17,.36),'glass',16,6)
            g.box((.44,.035,.07),(0,.57,-.45),'signal',.008)
        elif faction=='meridian':
            g.wedge((1.45,.53,1.25),(0,.38,.12),'hull')
            g.wedge((.82,.43,.79),(0,.84,.24),'dark')
            g.box((.60,.07,.10),(0,1.10,.29),'trim',.008)
            for x in (-.52,.52):g.box((.12,.48,.16),(x,.57,-.40),'trim',.01)
        elif faction=='concord':
            g.cylinder((0,.18,0),(0,.71,0),.52,'hull',16,.40)
            g.ring((0,.66,0),.56,.055,'trim',20,5)
            g.ring((0,.87,0),.33,.045,'signal',20,5)
            for a in range(4):
                angle=a*math.tau/4
                g.box((.23,.55,.23),(math.cos(angle)*.67,.42,math.sin(angle)*.67),'hull',.055)
        elif faction=='frontier':
            g.box((1.30,.40,1.02),(0,.31,.18),'hull',.02)
            g.box((.78,.32,.70),(-.20,.67,.15),'dark',.015)
            for x in (-.65,.65):
                for z in (-.36,.64):g.cylinder((x,.15,z),(x,.78,z),.026,'trim',6)
            g.box((1.44,.05,1.14),(0,.84,.14),'trim',.01)
        else:
            g.ellipsoid((-.10,.52,.06),(.58,.47,.63),'hull',14,8,.38)
            for i in range(7):
                a=i*math.tau/7
                g.cylinder((math.cos(a)*.57,.21,math.sin(a)*.61),(math.cos(a)*.29,.98,math.sin(a)*.29),.042,'trim',7,.018)
            g.ellipsoid((-.11,.79,-.32),(.22,.10,.12),'signal',10,5)
        g.cylinder((.35,.68,.39),(.35,1.19,.39),.023,'trim',8)
        g.box((.30,.05,.13),(.35,1.20,.39),'signal',.01)
        for x in (-.29,0,.29):g.box((.18,.055,.018),(x,.45,-.54),'glass',.006)
    elif role=='generator':
        if faction=='ark':
            g.box((.53,.20,.52),(0,.22,0),'hull',.045)
            for x in (-.17,.17):
                g.cylinder((x,.29,.03),(x,.69,.03),.13,'trim',12,.11)
                g.cylinder((x,.47,.03),(x,.52,.03),.135,'signal',12)
            vents(g,(0,.35,-.22),.30,3)
        elif faction=='meridian':
            g.wedge((.59,.53,.61),(0,.40,0),'hull')
            for x in (-.28,.28):g.box((.08,.45,.45),(x,.40,.02),'dark',.008)
            g.cylinder((0,.64,.04),(0,.85,.04),.13,'trim',10)
            g.cylinder((.18,.52,-.14),(.18,.76,-.14),.025,'signal',6)
            vents(g,(0,.68,-.15),.30,4)
        elif faction=='concord':
            g.cylinder((0,.13,0),(0,.69,0),.105,'hull',12)
            for y in (.30,.49,.67):g.ring((0,y,0),.23,.037,'trim' if y<.6 else 'signal',16,5)
            for x,z in ((-.28,-.2),(.28,-.2),(0,.28)):
                g.cylinder((x,.13,z),(x*.45,.55,z*.45),.024,'hull',8)
        elif faction=='frontier':
            g.box((.54,.30,.48),(0,.31,0),'hull',.02)
            for x in (-.23,.23):g.cylinder((x,.16,-.21),(x,.67,-.21),.023,'trim',6)
            for x in (-.16,0,.16):g.cylinder((x,.45,.08),(x,.61,.08),.064,'dark',10)
            g.box((.60,.04,.57),(0,.68,0),'trim',.01)
        else:
            g.ellipsoid((.035,.41,.02),(.25,.30,.27),'hull',12,7,.5)
            for y in (.26,.40,.54):g.ring((.035,y,.02),.24,.026,'trim',14,4)
            g.cylinder((-.12,.62,.10),(-.19,.91,.16),.062,'signal',7,.025)
        g.box((.22,.035,.06),(0,.18,-.35),'signal',.006)
    elif role=='refinery':
        if faction in ('ark','concord'):
            for x in (-.44,.44):
                g.cylinder((x,.14,.25),(x,.81,.25),.29,'hull',16,.23 if faction=='concord' else .29)
                g.ellipsoid((x,.82,.25),(.28,.13,.28),'trim',12,5)
                g.ring((x,.58,.25),.294,.02,'signal',16,4)
            g.box((.98,.27,.41),(0,.26,-.46),'hull',.06)
            if faction=='concord':g.ring((0,.93,.23),.25,.045,'signal',16,5)
        elif faction=='meridian':
            g.wedge((1.25,.49,1.20),(0,.36,.04),'hull')
            for x in (-.44,0,.44):
                g.cylinder((x,.48,.23),(x,.93,.23),.18,'dark',8,.14)
                g.cylinder((x,.91,.23),(x,1.0,.23),.19,'trim',8)
        elif faction=='frontier':
            for x in (-.45,.45):
                g.cylinder((x,.13,.23),(x,.92,.23),.27,'hull',14)
                for y in (.35,.65):g.ring((x,y,.23),.28,.018,'trim',14,4)
            g.box((1.40,.06,.37),(0,1.00,.23),'trim',.01)
            for x in (-.75,.75):g.cylinder((x,.15,.23),(x,1.0,.23),.025,'trim',6)
        else:
            for x,z,r in ((-.42,.27,.31),(.36,.17,.36),(-.10,-.35,.24)):
                g.ellipsoid((x,.45,z),(r,.33,r),'hull',12,6,.5)
                g.ring((x,.49,z),r*.94,.028,'trim',14,4)
            g.cylinder((-.30,.61,.21),(.35,.68,.16),.07,'signal',8)
        for x in (-.5,.5):
            g.cylinder((x,.18,-.68),(x,.40,-.35),.045,'trim',10)
            g.box((.21,.065,.30),(x,.16,-.61),'dark',.012)
        g.box((.47,.025,.19),(0,.17,-.72),'signal',.006)
    else:
        if faction=='ark':
            g.box((2.37,.59,1.12),(0,.41,.25),'hull',.12)
            for x in (-1.02,1.02):g.box((.27,.68,1.39),(x,.45,.08),'hull',.06)
            g.box((1.58,.13,.32),(0,.81,-.42),'hull',.04)
        elif faction=='meridian':
            g.wedge((2.55,.67,1.43),(0,.45,.11),'hull')
            for x in (-1.06,1.06):g.wedge((.35,.79,.48),(x,.52,-.52),'dark')
            g.box((1.77,.12,.24),(0,.84,-.49),'trim',.018)
        elif faction=='concord':
            for x in (-1.07,0,1.07):
                g.box((.22,.78,1.32),(x,.50,.10),'hull',.07)
                g.box((.18,.045,.77),(x,.94,.11),'signal',.012)
            g.box((2.35,.16,1.22),(0,.94,.14),'hull',.07)
            g.ring((0,1.08,.22),.29,.038,'trim',18,5)
        elif faction=='frontier':
            g.box((1.90,.53,1.10),(0,.39,.23),'hull',.014)
            for x in (-1.12,1.12):
                for z in (-.55,.71):g.box((.08,.92,.08),(x,.55,z),'trim',0)
            g.box((2.49,.09,1.47),(0,1.02,.08),'trim',.01)
            for x in (-.82,-.41,0,.41,.82):g.box((.035,.018,1.40),(x,1.08,.08),'dark',0)
        else:
            g.ellipsoid((0,.47,.20),(1.08,.35,.68),'hull',18,7,.2)
            for x in (-1.0,-.65,-.32,.32,.65,1.0):
                g.cylinder((x,.15,-.57),(x*.82,.97,.12),.055,'trim',8,.035)
            g.ring((0,.88,.29),.29,.065,'signal',18,5)
        # A visible loading apron and segmented shutter explain the production role.
        g.box((1.36,.39,.045),(0,.36,-.46),'dark',.01)
        for y in (.23,.31,.39,.47):g.box((1.27,.025,.018),(0,y,-.49),'trim',0)
        g.box((1.39,.035,.38),(0,.12,-.66),'trim',.012)
        for x in (-.57,.57):g.box((.045,.045,.30),(x,.15,-.65),'signal',.005)
        vents(g,(.60,.82,.35),.39,6)
    # Shared machinery grammar with faction-specific arrangement and material.
    # Service consoles, exposed conduits and fasteners add real geometry at
    # tactical zoom instead of relying on a colour swap or a plain roof box.
    g.box((w*.47,.18,.14),(0,.23,-d*.36),'hull',.018)
    for index in range(2 if role=='generator' else 4):
        count=2 if role=='generator' else 4
        x=(index-(count-1)/2)*min(.20,w*.18)
        g.box((.11,.075,.018),(x,.27,-d*.36-.077),'glass',.006)
    for sign in (-1,1):
        g.cylinder((sign*w*.39,.18,-d*.24),(sign*w*.39,.18,d*.24),.026,'trim',8)
        g.cylinder((sign*w*.39,.18,d*.24),(sign*w*.34,.47,d*.24),.026,'trim',8)
        for z in (-d*.32,d*.32):
            g.cylinder((sign*w*.38,.11,z),(sign*w*.38,.145,z),.035,'trim',6)
    vents(g,(0,.335,-d*.36),w*.32,4)
    for x in (-w*.28,w*.28):
        g.box((.12,.025,.055),(x,.14,-d*.40),'signal',.005)
    g.normalize_bounds(w-.12,d-.12)
    return g


def prop(kind):
    g=Geometry()
    if kind=='tree_broadleaf':
        g.cylinder((0,0,0),(.025,.67,.02),.055,'bark_trunk',8,.028)
        for x,z,y in ((-.18,.04,.80),(.18,.05,.88),(.02,-.18,.99)):
            g.cylinder((.01,.45,.01),(x,y-.08,z),.025,'bark_trunk',6,.012)
            g.ellipsoid((x,y,z),(.24,.25,.24),'foliage_leaf' if x>=0 else 'foliage_shadow',8,4,.15)
    elif kind=='tree_conifer':
        g.cylinder((0,0,0),(0,1.16,0),.048,'bark_trunk',8,.018)
        for i in range(4):
            g.cylinder((0,.31+i*.21,0),(0,.78+i*.19,0),.31-i*.055,
                       'foliage_leaf' if i%2 else 'foliage_shadow',10,0)
    elif kind=='shrub':
        for x,z,r in ((-.19,-.10,.20),(.15,-.04,.23),(0,.19,.19)):
            g.ellipsoid((x,r*.70,z),(r,r*.75,r),'foliage_leaf' if z<0 else 'foliage_shadow',8,4,.2)
    elif kind in ('boulder','basalt_spire','ice_spire'):
        if kind=='boulder':
            g.ellipsoid((0,.24,0),(.39,.28,.35),'stone',9,5,.42)
            g.ellipsoid((.23,.12,-.18),(.18,.17,.19),'stone',7,4,.23)
        else:
            pieces=((-.19,.14,.15,.72),(.14,.09,.13,.94),(-.06,-.18,.10,.67),(.23,-.20,.075,.38)) if kind=='ice_spire' else ((-.20,.13,.15,.56),(.06,.19,.13,.70),(.23,.05,.13,.80),(-.13,-.14,.13,.62),(.10,-.15,.12,.46),(-.31,-.07,.07,.36))
            for x,z,r,h in pieces:
                g.cylinder((x,0,z),(x+.025,h,z-.03),r,'ice' if kind=='ice_spire' else 'basalt',8 if kind=='ice_spire' else 6,r*(.18 if kind=='ice_spire' else .90))
    elif kind=='container':
        g.box((.73,.41,.44),(0,.205,0),'hull',.018)
        for x in (-.31,-.15,0,.15,.31):g.box((.018,.36,.46),(x,.205,0),'trim',0)
        g.box((.016,.27,.33),(.375,.20,0),'dark',0)
    elif kind=='antenna':
        g.box((.32,.10,.32),(0,.05,0),'dark',.01)
        g.cylinder((0,.10,0),(0,1.02,0),.023,'trim',8,.012)
        for y in (.55,.77,.95):g.box((.50-(y-.55)*.55,.024,.045),(0,y,0),'hull',.003)
        g.box((.09,.055,.08),(0,1.05,0),'signal',.006)
    elif kind=='ruin':
        g.box((.79,.09,.65),(0,.045,0),'stone',.014)
        g.box((.10,.54,.64),(-.29,.30,0),'hull',.008)
        g.wedge((.58,.40,.12),(.01,.24,.25),'stone')
        for x,z in ((.13,-.15),(.25,.05),(-.03,-.22)):
            g.wedge((.18,.14,.20),(x,.13,z),'stone')
    else:
        g.box((.76,.43,.63),(0,.25,0),'hull',.06)
        g.box((.28,.29,.018),(0,.20,-.325),'dark',.008)
        for x in (-.24,.24):g.box((.13,.08,.018),(x,.36,-.325),'glass',.004)
        g.box((.53,.06,.45),(0,.51,.03),'trim',.01)
    # A map prop may scale up to 1.2, so a base width <= .8 stays in one cell.
    g.normalize_bounds(.80,.80)
    return g


def export_glb(g, path, identity, materials):
    binary=bytearray();views=[];accessors=[];primitives=[];material_list=[]
    def append(values, element_type, component, count, minimum=None, maximum=None, target=34962):
        while len(binary)%4:binary.append(0)
        offset=len(binary);binary.extend(values)
        view=len(views);views.append({'buffer':0,'byteOffset':offset,'byteLength':len(values),'target':target})
        accessor={'bufferView':view,'componentType':component,'count':count,'type':element_type}
        if minimum is not None:accessor['min']=minimum;accessor['max']=maximum
        accessors.append(accessor);return len(accessors)-1
    all_vertices=[]
    for name,triangles in sorted(g.groups.items()):
        vertices=[];normals=[];uv=[]
        for tri in triangles:
            normal=normalized(cross(sub(tri[1],tri[0]),sub(tri[2],tri[0])))
            axis=max(range(3),key=lambda i:abs(normal[i]));uv_axes=[i for i in range(3) if i!=axis]
            vertices.extend(tri);normals.extend([normal]*3)
            uv.extend([(p[uv_axes[0]],p[uv_axes[1]]) for p in tri])
        all_vertices.extend(vertices)
        mins=[min(p[i] for p in vertices) for i in range(3)];maxs=[max(p[i] for p in vertices) for i in range(3)]
        pack=lambda points:struct.pack('<'+'f'*sum(len(p) for p in points),*(value for p in points for value in p))
        position=append(pack(vertices),'VEC3',5126,len(vertices),mins,maxs)
        normal=append(pack(normals),'VEC3',5126,len(normals))
        texcoord=append(pack(uv),'VEC2',5126,len(uv))
        color,metallic,roughness=materials[name]
        material={'name':name,'pbrMetallicRoughness':{'baseColorFactor':[v/255 for v in color]+[1.0],
                  'metallicFactor':metallic,'roughnessFactor':roughness},'doubleSided':False}
        if name=='signal':material['emissiveFactor']=[v/255*.24 for v in color]
        material_list.append(material)
        primitives.append({'attributes':{'POSITION':position,'NORMAL':normal,'TEXCOORD_0':texcoord},'material':len(material_list)-1,'mode':4})
    doc={'asset':{'version':'2.0','generator':'PulsarArk original procedural RTS024 v1'},
         'scene':0,'scenes':[{'nodes':[0]}],'nodes':[{'name':identity,'mesh':0}],
         'meshes':[{'name':identity,'primitives':primitives}],
         'materials':material_list,'buffers':[{'byteLength':len(binary)}],
         'bufferViews':views,'accessors':accessors,
         'extras':{'provenance':'project-original','coordinates':'+Y up, -Z forward; cells; centre-bottom pivot',
                   'rigged':False,'generator_version':VERSION}}
    data=json.dumps(doc,sort_keys=True,separators=(',',':')).encode()
    data+=b' '*((-len(data))%4);binary.extend(b'\0'*((-len(binary))%4))
    output=struct.pack('<III',0x46546c67,2,12+8+len(data)+8+len(binary))
    output+=struct.pack('<II',len(data),0x4e4f534a)+data+struct.pack('<II',len(binary),0x004e4942)+binary
    path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(output)
    minimum=[round(min(p[i] for p in all_vertices),6) for i in range(3)]
    maximum=[round(max(p[i] for p in all_vertices),6) for i in range(3)]
    try:relative=str(path.relative_to(DESTINATION))
    except ValueError:relative=path.name
    return {'file':relative,'triangles':len(all_vertices)//3,'vertices':len(all_vertices),
            'bounds':{'min':minimum,'max':maximum},'materials':[m['name'] for m in material_list],
            'bytes':len(output),'sha256':sha256(output).hexdigest(),'geometry_sha256':sha256(bytes(binary)).hexdigest()}


def surface_fields(kind,n=512):
    # Inclusive period endpoints make all opposite texture edges bit-identical.
    a=np.linspace(0,math.tau,n,dtype=np.float64);x,y=np.meshgrid(a,a)
    broad=(np.sin(3*x+1.7*np.sin(2*y))+np.cos(4*y+.9*np.sin(3*x)))*.25
    fine=(np.sin(61*x+29*y)+np.cos(73*y-41*x)+np.sin(137*x+113*y))*.11
    middle=np.sin(13*x+7*y)*np.cos(11*y-5*x)*.25
    height=.5+broad*.3+middle*.2+fine*.1
    base={
        'grass':(76,99,55),'soil':(119,91,63),'sand':(187,154,103),
        'basalt':(66,70,72),'ice':(155,194,203),'concrete':(121,130,128),
        'metal':(96,113,119),'regolith':(129,125,119),'water':(42,101,123),'lava':(59,52,46),
    }[kind]
    roughness={'grass':.93,'soil':.95,'sand':.90,'basalt':.83,'ice':.34,'concrete':.88,'metal':.48,'regolith':.96,'water':.20,'lava':.76}[kind]
    metallic=.80 if kind=='metal' else .02 if kind in ('basalt','ice') else 0.
    color=np.empty((n,n,3),dtype=np.float64)
    for channel in range(3):color[:,:,channel]=base[channel]*(1.+broad*.20+middle*.10+fine*.08)
    if kind=='grass':
        blades=np.maximum(0,np.sin(91*x+9*np.sin(5*y))-.55)*np.maximum(0,np.sin(43*y+7*x))
        height+=blades*.11;color[:,:,1]+=blades*19;color[:,:,0]+=blades*9
        color[:,:,0]+=np.maximum(0,broad)*22
    elif kind=='sand':
        dune=np.sin(7*x+1.4*np.sin(3*y))*.18
        height+=dune;color+=dune[:,:,None]*33
    elif kind in ('basalt','ice','lava'):
        nearest=np.full((n,n),100.);second=np.full((n,n),100.)
        for i in range(5):
            for j in range(5):
                cx=((i+.5+.23*math.sin(i*17+j*11))/5)*math.tau
                cy=((j+.5+.23*math.cos(i*7+j*13))/5)*math.tau
                dx=np.minimum(np.abs(x-cx),math.tau-np.abs(x-cx));dy=np.minimum(np.abs(y-cy),math.tau-np.abs(y-cy))
                dist=dx*dx+dy*dy;mask=dist<nearest
                second=np.where(mask,nearest,np.minimum(second,dist));nearest=np.minimum(nearest,dist)
        edge=np.exp(-np.maximum(second-nearest,0)*37)
        height-=edge*(.20 if kind!='ice' else .10)
        if kind=='lava':
            color=color*(1-edge[:,:,None]*.4)+edge[:,:,None]*np.array([210,77,16])
        elif kind=='ice':
            color+=edge[:,:,None]*np.array([32,43,44]);height+=middle*.1
        else:color-=edge[:,:,None]*28
    elif kind in ('concrete','metal'):
        seam=np.maximum(np.exp(-np.sin(4*x)**2*120),np.exp(-np.sin(4*y)**2*120))
        height-=seam*.15;color-=seam[:,:,None]*30
        if kind=='metal':
            tread=np.maximum(0,np.cos(30*x+30*y)-.68)*np.maximum(0,np.cos(30*x-30*y)-.15)
            height+=tread*.10;color+=tread[:,:,None]*20
    elif kind=='regolith':
        for i in range(12):
            cx=(.27+i*.6180339)%1*math.tau;cy=(.13+i*.4142135)%1*math.tau
            dx=np.minimum(np.abs(x-cx),math.tau-np.abs(x-cx));dy=np.minimum(np.abs(y-cy),math.tau-np.abs(y-cy))
            radius=.13+(i%4)*.06;r=np.sqrt(dx*dx+dy*dy)/radius
            crater=np.exp(-r*r*3)*-.11+np.exp(-(r-1.05)**2*25)*.06
            height+=crater;color+=crater[:,:,None]*90
    elif kind=='water':
        height=.5+.10*np.sin(9*x+2*np.sin(4*y))+.035*np.sin(31*y+11*x)
        color+=((height-.5)*85)[:,:,None]
    color=np.clip(np.rint(color),0,255).astype(np.uint8)
    dx=(np.roll(height,-1,axis=1)-np.roll(height,1,axis=1))*7
    dy=(np.roll(height,-1,axis=0)-np.roll(height,1,axis=0))*7
    normal=np.stack((-dx,dy,np.ones_like(height)),axis=2)
    normal/=np.linalg.norm(normal,axis=2)[:,:,None]
    normal=np.clip(np.rint((normal*.5+.5)*255),0,255).astype(np.uint8)
    orm=np.stack((np.clip(.93+(height-.5)*.14,0,1),np.clip(roughness+fine*.09,0,1),np.full_like(height,metallic)),axis=2)
    orm=np.clip(np.rint(orm*255),0,255).astype(np.uint8)
    for image in (color,normal,orm):
        image[:,-1]=image[:,0];image[-1,:]=image[0,:]
    return {'albedo':color,'normal':normal,'orm':orm}


def build():
    DESTINATION.mkdir(parents=True,exist_ok=True)
    records=[]
    for faction in FACTIONS:
        for role in ROLES:
            g=building(faction,role) if role in FOOTPRINTS else vehicle(faction,role)
            record=export_glb(g,DESTINATION/faction/(role+'.glb'),faction+'_'+role,material_specs(faction))
            record.update(faction=faction,role=role,footprint=list(FOOTPRINTS.get(role,(1,1))),lod=0)
            records.append(record)
    for kind in PROPS:
        record=export_glb(prop(kind),DESTINATION/'props'/(kind+'.glb'),kind,material_specs())
        record.update(kind=kind,footprint=[1,1],lod=0)
        records.append(record)
    textures=[]
    materials=DESTINATION/'materials';materials.mkdir(exist_ok=True)
    for kind in SURFACES:
        for channel,array in surface_fields(kind).items():
            path=materials/(kind+'_'+channel+'.png')
            Image.fromarray(array).save(path,optimize=False,compress_level=9)
            textures.append({'file':str(path.relative_to(DESTINATION)),'surface':kind,'channel':channel,
                             'width':512,'height':512,'seamless_edges':True,'bytes':path.stat().st_size,
                             'sha256':sha256(path.read_bytes()).hexdigest()})
    manifest={'version':VERSION,'origin':'Original mathematical mesh construction and deterministic procedural texture synthesis.',
              'license':'project-original; no third-party art or proprietary game assets',
              'source':'tools/build_surface_assets.py','source_sha256':sha256(Path(__file__).read_bytes()).hexdigest(),
              'coordinates':'+Y up, -Z forward; centre-bottom pivot; one world unit = one battlefield cell',
              'material_convention':'ORM: red=occlusion, green=roughness, blue=metallic; normal map tangent-space RGB',
              'factions':list(FACTIONS),'roles':list(ROLES),'assets':records,'textures':textures,
              'limitations':['Procedural development art, not C&C3 visual parity','LOD0 only; no authored LOD1 or rig',
                             'No animations or damage meshes','GPU and Android performance require separate measurement']}
    (DESTINATION/'surface_assets.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    return {'models':len(records),'textures':len(textures),'triangles_min':min(r['triangles'] for r in records),
            'triangles_max':max(r['triangles'] for r in records),'bytes':sum(r['bytes'] for r in records+textures)}


if __name__=='__main__':
    print(json.dumps(build(),indent=2))
