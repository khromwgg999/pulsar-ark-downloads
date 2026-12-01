"""Additive body presentation profiles: existing galaxy and planet IDs unchanged.
Physical quantities are not changed by artistic or gameplay presentation.
"""
from dataclasses import dataclass, asdict
from hashlib import sha256
from .body_materials import material_for, Material, PALETTES
from .universe import System, generate_system, validate_system_count, MAX_CATALOG_EXPORT

VERSION=1
PROFILES={
 'rocky':('solid','surface',('survey','mining','ruins')), 'ice':('solid','surface',('ice_cores','survey','rescue')),
 'gas':('gas','orbital',('atmosphere','harvest','storm')), 'ocean':('liquid','platform',('survey','rescue','ocean_samples')),
 'volcanic':('solid','surface',('thermal','mining','evacuate')), 'star':('plasma','orbital',('spectroscopy','flare_watch')),
 'pulsar':('compact','orbital',('timing','radiation_survey')), 'magnetar':('compact','orbital',('magnetic_survey','flare_watch')),
 'black_hole':('compact','orbital',('lensing','accretion_survey')), 'asteroid':('solid','surface',('mining','salvage')),
 'comet':('solid','orbital',('volatile_sample','tracking')), 'moon':('solid','surface',('survey','ruins','mining')),
}
@dataclass(frozen=True)
class BodyProfile:
    body_id: str
    family: str
    matter: str
    operations: str
    activities: tuple[str,...]
    material: Material
    visual_variant: int
    climate_variant: int
    hazard_grade: int
    profile_version: int = VERSION

def profile_for(body_id: str, family: str) -> BodyProfile:
    if family not in PROFILES or family not in PALETTES or not isinstance(body_id,str) or not 0<len(body_id)<=128:
        raise ValueError('unknown body profile')
    h=sha256(f'body-profile-v{VERSION}:{body_id}:{family}'.encode()).digest()
    matter,operations,activities=PROFILES[family]
    base_hazard={'rocky':1,'ice':2,'gas':3,'ocean':2,'volcanic':3,'star':3,'pulsar':4,'magnetar':5,'black_hole':5,'asteroid':1,'comet':2,'moon':1}[family]
    return BodyProfile(body_id,family,matter,operations,activities,material_for(body_id,family),h[0]%16,h[1]%8,base_hazard)

def system_profiles(system: System) -> tuple[BodyProfile,...]:
    # Stars stay ordinary when the saved generator says so. Do not silently
    # reclassify occupied systems into compact remnants or change their orbits.
    return (profile_for(system.id+'-star','star'),)+tuple(profile_for(p.id,p.kind) for p in system.planets)

def catalogue(seed: str, count: int=300):
    validate_system_count(count)
    if count>MAX_CATALOG_EXPORT: raise ValueError('offline export budget exceeded')
    return {'version':VERSION,'systems':[{'system_id':s.id,'spectral_class':s.spectral_class,'bodies':[asdict(p) for p in system_profiles(s)]} for s in (generate_system(seed,i) for i in range(count))]}
