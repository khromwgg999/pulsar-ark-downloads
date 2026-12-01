"""Experimental integer sector positions (millimetres), with camera-relative floats.
This is a numerical reference, not a Godot scene or an approved world scale.
"""
from dataclasses import dataclass

SECTOR_MM = 1_000_000_000  # 1000 km; provisional lab convention

@dataclass(frozen=True)
class Axis:
    sector: int
    offset_mm: int

    def __post_init__(self):
        if type(self.sector) is not int or type(self.offset_mm) is not int:
            raise TypeError('integer components required')
        carry, remainder = divmod(self.offset_mm, SECTOR_MM)
        object.__setattr__(self,'sector',self.sector+carry)
        object.__setattr__(self,'offset_mm',remainder)

    def move(self, delta_mm: int) -> 'Axis':
        if type(delta_mm) is not int:
            raise TypeError('integer displacement required')
        return Axis(self.sector,self.offset_mm+delta_mm)

    def relative_mm(self, origin: 'Axis') -> int:
        return (self.sector-origin.sector)*SECTOR_MM+self.offset_mm-origin.offset_mm

@dataclass(frozen=True)
class Position:
    x: Axis
    y: Axis
    z: Axis

    def local_metres(self, origin: 'Position', radius_m: int=20_000) -> tuple[float,float,float]:
        """Reject remote entities before converting to local floating-point positions.
        Radius is a provisional per-axis bound, not an actual spherical visibility test.
        """
        if type(radius_m) is not int or radius_m<=0:
            raise ValueError('positive integer radius required')
        d=tuple(a.relative_mm(b) for a,b in zip((self.x,self.y,self.z),(origin.x,origin.y,origin.z)))
        if any(abs(v)>radius_m*1000 for v in d):
            raise ValueError('entity outside local coordinate budget')
        return tuple(v/1000 for v in d)
