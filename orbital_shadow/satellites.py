"""The satellites we watch and where their picture strip falls on the ground."""
from collections import namedtuple
from math import asin, radians, sin

from orbital_shadow.geo import EARTH_KM

# near_km/far_km: the strip's edges, measured sideways from the point under the satellite.
# side "right" = the strip sits right of the path (looking forward); "both" = centered.
# min_sun_deg: cameras need the sun at least this high (radar sees in the dark: -90).
Sat = namedtuple("Sat", "kind near_km far_km side min_sun_deg")


def ground_offset_km(incidence_deg, altitude_km):
    """How far sideways a radar satellite looks when its beam hits the ground at this angle."""
    look = asin(EARTH_KM * sin(radians(incidence_deg)) / (EARTH_KM + altitude_km))
    return EARTH_KM * (radians(incidence_deg) - look)


# Sentinel-1 from 693 km, right-looking. Over the Baltic it uses IW mode (incidence 29.1-46.0 deg)
# and, near sea ice, EW mode (18.9-47.0 deg); the strip here is the reach of both.
S1 = Sat("radar", ground_offset_km(18.9, 693), ground_offset_km(47.0, 693), "right", -90.0)
# MSI camera, 290 km strip. Real Baltic images in Nov-Dec 2026 went down to a 5.3 deg sun.
S2 = Sat("optical", 0.0, 145.0, "both", 5.0)
# OLI camera, 185 km strip. Free Level-2 scenes over Helsinki in 2026 stopped below a 15.4 deg sun.
LANDSAT = Sat("optical", 0.0, 92.5, "both", 15.0)

# Left out: Sentinel-1B failed in 2021, Landsat 7 has retired, and Sentinel-1A took no images
# over Helsinki or Bornholm in the 30 days to 2026-12-16 (ESA catalogue), so its passes were false alarms.
SATELLITES = {
    "SENTINEL-1C": S1,
    "SENTINEL-1D": S1,
    "SENTINEL-2A": S2,
    "SENTINEL-2B": S2,
    "SENTINEL-2C": S2,
    "LANDSAT 8": LANDSAT,
    "LANDSAT 9": LANDSAT,
}
CELESTRAK_NAMES = ["SENTINEL-1", "SENTINEL-2", "LANDSAT"]  # name searches that cover every satellite above
