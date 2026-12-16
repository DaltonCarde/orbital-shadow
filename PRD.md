# OrbitalShadow: product outline

## Problem
Free satellite pictures of the sea exist (Sentinel-1 radar, Sentinel-2 and Landsat cameras), but finding out which ones caught a given ship, or when the next one will, means reading orbit data, knowing each sensor's strip geometry, and searching image catalogues by hand.

## Goal
A local-first, open-source tool that:
1. predicts when each free imaging satellite's picture strip covers each ship in a live AIS feed,
2. confirms against the real image catalogue whether a picture was actually taken, and links it,
3. shows it on an offline map.

## Users
- Maritime OSINT researchers and journalists (for example, checking ships that switched off AIS)
- Students and hobbyists learning orbits and remote sensing
- People reading the code on GitHub

## Non-goals
- Spy or military satellites: their orbits and sensors aren't public, and "who is watching you now" mostly helps people hide.
- Commercial SAR (ICEYE, Capella, Umbra) in Phase 1: they point wherever customers pay, so only "could reach" is knowable. Maybe later, clearly labeled as potential reach.
- Paid data, accounts, or cloud hosting.

## Data sources
| Source | What | Limits and rules |
|--------|------|------------------|
| CelesTrak `gp.php?NAME=...&FORMAT=json` | Orbit records (OMM) for SENTINEL-1, SENTINEL-2, LANDSAT | Updates every 2 h. Download at most once per 2 h; never retry a 403/404; 50 errors in 2 h gets the IP firewalled |
| Digitraffic `meri.digitraffic.fi/api/ais/v1/locations` | Live Baltic ship positions (about 880 ships, median about 2 min old) | CC BY 4.0 with credit. `Digitraffic-User` header (app name, no personal info), gzip. 60 requests/min per IP without the header, more with it. Content cached 60 s |
| Copernicus Data Space OData catalogue | Real Sentinel images by place and time | Free search, no key (Phase 2) |
| Earth Search STAC `landsat-c2-l2` | Real Landsat images | Free search, no key (Phase 2) |
| adsb.lol `/v2/point` | Aircraft, optional | 500 requests/day per IP, **shared with Ionosphere-X**: on-demand snapshots only (Phase 4) |

## Definitions
- **Picture strip:** the band of ground a sensor sees, as distances sideways from the point under the satellite. Sentinel-1: 213-637 km to the right (IW 29.1-46.0 and EW 18.9-47.0 degree incidence from 693 km). Sentinel-2: 145 km each side. Landsat: 92.5 km each side.
- **Pass covers a ship:** at the moment the ship is closest to the satellite's ground track, its sideways distance is inside the strip, on the right side, and (cameras only) the sun is at least the sensor's minimum height: Sentinel-2 5 degrees, Landsat 15 degrees.
- **Usable ship:** a numeric position inside a rough Baltic box (53-67 N, 9-35 E). Blanks, AIS "no position" (91/181) and strays are skipped, so one bad position can't stretch the search area.
- **Satellites watched:** Sentinel-1C/1D, Sentinel-2A/2B/2C, Landsat 8/9. Left out: Sentinel-1B (failed 2021), Landsat 7 (retired), Sentinel-1A (no Baltic images in the 30 days to 2026-12-16).

## Validation (Phase 1)
14 days to 2026-12-16 at Helsinki (60.16 N, 24.96 E) and Bornholm (55.1 N, 15.0 E), predictions vs. ESA's catalogue:

| Point | Family | Predicted passes | With a real image | Real images | Predicted |
|-------|--------|------------------|-------------------|-------------|-----------|
| Helsinki | Sentinel-1 | 18 | 14 | 15 | 15 |
| Helsinki | Sentinel-2 | 8 | 5 | 5 | 5 |
| Bornholm | Sentinel-1 | 20 | 10 | 12 | 12 |
| Bornholm | Sentinel-2 | 8 | 8 | 8 | 8 |

Every real image was predicted within 3 minutes. Extra predictions are passes where ESA didn't image, which Phase 2 handles.

## Architecture
```
orbital_shadow/
  fetch.py       internet only: CelesTrak (2 h cache) + Digitraffic
  satellites.py  satellites and strip geometry
  geo.py         pure math: Earth rotation, ground point, sun height
  passes.py      pure math: pass windows, per-ship coverage
  report.py      command line
tests/           offline tests (no network)
data/            orbit cache and later history (git-ignored)
```

## Phases
1. **Pass prediction + report** (done)
2. **Catalogue check:** for each pass, ask Copernicus / Earth Search whether an image exists, and print its link
3. **Ship history:** save positions so past passes use where the ship really was, not where it is now
4. **Map + aircraft:** offline HTML map of strips and ships; optional adsb.lol snapshot on demand

## Risks
- Predicted ≠ imaged: ESA's acquisition plans skip passes (Phase 2 fixes this).
- Moving ships: future passes assume a ship stays put, which is fine for anchored ships but rough for ones under way.
- Coverage: Digitraffic covers the Baltic around Finland only, and ships can turn AIS off.
- Orbit age: predictions further out than about 3 days get less accurate, so `--hours` is capped at 72.

## Open questions
- Should Phase 2 use ESA's published Sentinel-1 acquisition plans for future passes too?
- Add a second ship feed (aisstream.io, free key) for wider coverage?
