"""Earth and sun geometry. Pure math, no network."""
from datetime import datetime, timezone
from math import acos, asin, atan2, cos, degrees, radians, sin, sqrt

EARTH_KM = 6371.0  # mean radius, for distances along the ground
WGS84_A = 6378.137
WGS84_E2 = 0.00669437999014  # WGS84 eccentricity squared
J2000 = datetime(2000, 1, 1, 12, tzinfo=timezone.utc)


def days_since_j2000(when):
    return (when - J2000).total_seconds() / 86400


def gmst(when):
    """Earth's rotation angle in radians (UT1 taken as UTC: well under 1 km of error)."""
    return radians((280.46061837 + 360.98564736629 * days_since_j2000(when)) % 360)


def teme_to_latlon(r_km, when):
    """Point on the ground under a satellite: TEME position (km) -> geodetic (lat, lon) degrees."""
    g = gmst(when)
    x = r_km[0] * cos(g) + r_km[1] * sin(g)
    y = -r_km[0] * sin(g) + r_km[1] * cos(g)
    z = r_km[2]
    p = sqrt(x * x + y * y)
    lat = atan2(z, p * (1 - WGS84_E2))
    for _ in range(3):  # converges to well under a meter
        n = WGS84_A / sqrt(1 - WGS84_E2 * sin(lat) ** 2)
        lat = atan2(z + WGS84_E2 * n * sin(lat), p)
    return degrees(lat), degrees(atan2(y, x))


def unit(lat, lon):
    """Direction from Earth's center to (lat, lon), as an x, y, z unit vector."""
    la, lo = radians(lat), radians(lon)
    return (cos(la) * cos(lo), cos(la) * sin(lo), sin(la))


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def km_between(u, v):
    return EARTH_KM * acos(max(-1.0, min(1.0, dot(u, v))))


def sun_elevation(lat, lon, when):
    """Sun height above the horizon in degrees (USNO low-precision formula, about 0.5 degree)."""
    d = days_since_j2000(when)
    g = radians(357.529 + 0.98560028 * d)
    ecl_lon = radians(280.459 + 0.98564736 * d + 1.915 * sin(g) + 0.020 * sin(2 * g))
    tilt = radians(23.439 - 0.00000036 * d)
    ra = atan2(cos(tilt) * sin(ecl_lon), cos(ecl_lon))
    dec = asin(sin(tilt) * sin(ecl_lon))
    hour_angle = gmst(when) + radians(lon) - ra
    la = radians(lat)
    return degrees(asin(sin(la) * sin(dec) + cos(la) * cos(dec) * cos(hour_angle)))


def bearing(lat1, lon1, lat2, lon2):
    """Compass direction in degrees from point 1 toward point 2 (0 = north, 90 = east)."""
    la1, la2, dlon = radians(lat1), radians(lat2), radians(lon2 - lon1)
    return degrees(atan2(sin(dlon) * cos(la2), cos(la1) * sin(la2) - sin(la1) * cos(la2) * cos(dlon))) % 360


def destination(lat, lon, bearing_deg, km):
    """The point `km` along the ground from (lat, lon) heading `bearing_deg`; negative km goes the other way."""
    la, d, b = radians(lat), km / EARTH_KM, radians(bearing_deg)
    la2 = asin(sin(la) * cos(d) + cos(la) * sin(d) * cos(b))
    lon2 = radians(lon) + atan2(sin(b) * sin(d) * cos(la), cos(d) - sin(la) * sin(la2))
    return degrees(la2), (degrees(lon2) + 540) % 360 - 180
