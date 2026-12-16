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

# Wide-view imagers: MODIS (2330 km wide, 250 m pixels) and VIIRS (3040 km, 375 m). Most ships are smaller than
# one pixel, so these show clouds, ice, smoke and big slicks rather than single ships. Their heat bands work at
# night, so there is no sun limit.
MODIS = Sat("wide", 0.0, 1165.0, "both", -90.0)
VIIRS = Sat("wide", 0.0, 1520.0, "both", -90.0)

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
    # Terra MODIS and Suomi NPP VIIRS are left out: NASA's catalogue had no pictures from them over
    # Tampa in the 36 h to 2026-12-16 12:00 UTC (Terra is near the end of its life).
    "AQUA": MODIS,
    "NOAA 20 (JPSS-1)": VIIRS,
    "NOAA 21 (JPSS-2)": VIIRS,
}
# Commercial radar fleets (ICEYE, Capella, Umbra; about 80 satellites at 500-600 km). Their pictures are sold to
# order and their catalogues need an account, so we can only show how far each could look: a "reach" strip, never
# a confirmed picture. They roll to look left or right, out to about 45 deg incidence.
# shortcut: the ~100 km gap straight under the track (radar can't look straight down) is drawn as reachable.
REACH = Sat("reach", 0.0, ground_offset_km(45.0, 550), "both", -90.0)
COMMERCIAL_NAMES = ["ICEYE", "CAPELLA", "UMBRA"]  # CelesTrak name searches; every object found gets REACH

CELESTRAK_NAMES = ["SENTINEL-1", "SENTINEL-2", "LANDSAT", "AQUA", "NOAA 20", "NOAA 21"]  # name searches that cover every satellite above
