"""Bound elliptical two-body orbits; positions in metres, time in seconds."""
import math
from dataclasses import dataclass

G = 6.67430e-11
SOLAR_MASS_KG = 1.98847e30
TAU = math.tau


@dataclass(frozen=True)
class Orbit:
    semi_major_m: float
    eccentricity: float
    parent_mass_kg: float
    epoch_anomaly_rad: float = 0.0

    def __post_init__(self):
        if not all(math.isfinite(x) for x in (self.semi_major_m, self.eccentricity, self.parent_mass_kg, self.epoch_anomaly_rad)):
            raise ValueError('non-finite orbit parameter')
        if not 1 <= self.semi_major_m <= 1e17 or not 1e10 <= self.parent_mass_kg <= 1e38 or not 0 <= self.eccentricity < 1:
            raise ValueError('unsupported bound orbit')

    @property
    def period(self):
        return TAU * math.sqrt(self.semi_major_m**3 / (G*self.parent_mass_kg))

    def eccentric_anomaly(self, t):
        if not math.isfinite(t):
            raise ValueError('non-finite time')
        m = (self.epoch_anomaly_rad % TAU + TAU*((t % self.period)/self.period)) % TAU
        lo, hi = 0.0, TAU
        # Monotone Kepler equation; bisection robust near e=1.
        for _ in range(56):
            mid = (lo+hi)/2
            if mid-self.eccentricity*math.sin(mid) < m:
                lo = mid
            else:
                hi = mid
        return (lo+hi)/2

    def position(self, t):
        e = self.eccentricity
        a = self.semi_major_m
        E = self.eccentric_anomaly(t)
        return (a*(math.cos(E)-e), a*math.sqrt((1-e)*(1+e))*math.sin(E))
