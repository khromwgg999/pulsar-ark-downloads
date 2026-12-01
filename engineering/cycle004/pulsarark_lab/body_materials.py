"""Stable per-body material parameters; not a scientific classification engine."""
from hashlib import sha256
from dataclasses import dataclass
PALETTES = {'rocky':((.32,.23,.17),(.69,.58,.44)), 'ice':((.17,.35,.55),(.78,.91,1.)), 'gas':((.45,.25,.13),(.94,.76,.48)), 'ocean':((.02,.16,.35),(.22,.62,.65)), 'volcanic':((.12,.08,.08),(1.,.28,.04)), 'star':((.9,.35,.08),(1.,.94,.65)), 'pulsar':((.12,.25,.7),(.65,.9,1.)), 'magnetar':((.25,.08,.6),(.95,.55,1.)), 'black_hole':((.02,.01,.03),(.9,.48,.12)), 'asteroid':((.2,.19,.18),(.55,.53,.49)), 'comet':((.2,.32,.4),(.73,.9,1.)), 'moon':((.22,.23,.24),(.64,.65,.66))}
@dataclass(frozen=True)
class Material:
    id: str
    family: str
    base: tuple
    accent: tuple
    noise_seed: int
    roughness: float
    bands: int
    emission: float

def material_for(body_id, family):
    if not isinstance(body_id,str) or not body_id or family not in PALETTES: raise ValueError('invalid body')
    h=sha256(('material-v1:'+body_id+':'+family).encode()).digest()
    a,b=PALETTES[family]
    tint=lambda c,offset: tuple(round(min(1.,v*(.8+h[offset+i]/255*.4)),4) for i,v in enumerate(c))
    return Material('mat-'+h.hex(),family,tint(a,0),tint(b,3),int.from_bytes(h[6:10],'big'),round(.25+h[10]/255*.7,3),3+h[11]%17,round((.8+h[12]/255*2) if family in ('star','pulsar','magnetar','volcanic','black_hole') else 0.,3))
