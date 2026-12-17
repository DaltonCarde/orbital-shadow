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
- Confirmed commercial SAR pictures (ICEYE, Capella, Umbra): they point wherever customers pay and their catalogues need an account, so only "could reach" is knowable. Phase 4 shows that, opt-in and labeled as potential reach.
- Paid data, accounts, or cloud hosting.

## Data sources
| Source | What | Limits and rules |
|--------|------|------------------|
| CelesTrak `gp.php?NAME=...&FORMAT=json` | Orbit records (OMM) for SENTINEL-1, SENTINEL-2, LANDSAT, AQUA, NOAA 20, NOAA 21 | Updates every 2 h. Download at most once per 2 h; never retry a 403/404; 50 errors in 2 h gets the IP firewalled |
| Digitraffic `meri.digitraffic.fi/api/ais/v1/locations` | Live Baltic ship positions (about 880 ships, median about 2 min old) | CC BY 4.0 with credit. `Digitraffic-User` header (app name, no personal info), gzip. 60 requests/min per IP without the header, more with it. Content cached 60 s |
| Copernicus Data Space OData catalogue `catalogue.dataspace.copernicus.eu/odata/v1/Products` | Real Sentinel pictures by place and time, with `GeoFootprint` outlines and quicklooks (`Assets(<id>)/$value`, no login) | Search needs no key. No published per-minute limit for anonymous search (the quotas page lists account limits only: 2000/min applies to S3). `$top` max 1000 (default 20), `$skip` max 10 000. We send one search per family per run, cached 1 h |
| Earth Search STAC `landsat-c2-l2` | Real Landsat pictures | Free search, no key, no rate-limit headers seen. Level-2 scenes appear about 11 days after the pass. Thumbnails sit in a requester-pays bucket, and USGS previews need a login, so there's a link only |
| Copernicus Browser `browser.dataspace.copernicus.eu/?lat=&lng=&zoom=&datasetId=&fromTime=&toTime=` | Viewing a picture | Dataset IDs checked in the app (2026-12-16): `S1_CDAS_{IW,EW}_{VVVH,HHHV,VV,HH}`, `S2_L1C_CDAS`, `S2_L2A_CDAS`. Asks to log in or "use anonymously" (cookie terms) first |
| adsb.lol `/v2/point/{lat}/{lon}/{nm}` | Aircraft, context only (never counted) | Small keyless daily limit per IP, **shared with Ionosphere-X**: one request per map build, cached 5 min. ODbL 1.0 |
| NOAA NDBC `activestations.xml` | Buoys and coastal stations, used as targets where there is no keyless ship feed | Public domain, cached 24 h |
| NASA CMR `granules.json` | Real MODIS (Aqua `MYD021KM`) and VIIRS (NOAA-20/21 `VJ102IMG`/`VJ202IMG`) pictures with outlines | No key. `page_size` max 2000; one search per collection per run, cached 1 h. Links go to NASA Worldview (no login) |
| CelesTrak `NAME=ICEYE`, `CAPELLA`, `UMBRA` | Commercial radar orbits, only with `webmap --commercial` | Same 2 h rule and failure marker as the other orbits |

## Definitions
- **Picture strip:** the band of ground a sensor sees, as distances sideways from the point under the satellite. Sentinel-1: 213-637 km to the right (IW 29.1-46.0 and EW 18.9-47.0 degree incidence from 693 km). Sentinel-2: 145 km each side. Landsat: 92.5 km each side.
- **Pass covers a ship:** at the moment the ship is closest to the satellite's ground track, its sideways distance is inside the strip, on the right side, and (cameras only) the sun is at least the sensor's minimum height: Sentinel-2 5 degrees, Landsat 15 degrees.
- **Usable ship:** a numeric position inside a rough Baltic box (53-67 N, 9-35 E). Blanks, AIS "no position" (91/181) and strays are skipped, so one bad position can't stretch the search area.
- **Picture:** all catalogue files from one acquisition. Sentinel-1: one datatake (the 6-character ID in the name), covering its RAW, SLC, GRD and OCN files. GRD is the ready-to-view picture, so its quicklook is shown. `_COG` files are format copies and are skipped. Sentinel-2: one datatake's 100 km tiles (L1C and L2A).
- **Match:** a picture belongs to a pass if it's from the same satellite and its time is within 10 minutes of the pass (a Sentinel-2 file carries its datatake's start time, minutes before it reaches the Baltic; passes of one satellite are 100 minutes apart). Validation keeps the strict 3-minute rule.
- **Imaged:** the ship lies inside a picture's real outline (point-in-polygon on `GeoFootprint`), not just inside the predicted strip.
- **Not in the catalogue yet:** no picture, and the pass was less than 24 h ago (Sentinel-1: about 1 h in European waters, up to 24 h elsewhere), 12 h (Sentinel-2) or 14 days (Landsat).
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

`python -m orbital_shadow.validate` reruns this scoring for the 14 days ending a few hours ago. On 2026-12-16 (window ending 12:00 UTC) it found 14/14, 5/5, 10/10 and 9/9: 38 of 38 real pictures predicted. Phase 1's window ended earlier that day and counted 40.

## Live check (Phase 2)
`report --past 48` on 2026-12-16: 15 past passes over 876 ships, 13 imaged, 1 picture taken with the ships outside it, 1 too recent to be published, 0 with no picture at all. Over a whole sea area, some part of nearly every pass gets imaged. The per-ship "In picture" count is the useful number. Quicklooks downloaded as PNG (radar) and JPEG (camera).

## Architecture
```
orbital_shadow/
  fetch.py       internet only: CelesTrak (2 h cache), Digitraffic, catalogues (1 h cache), quicklooks
  satellites.py  satellites and strip geometry
  geo.py         pure math: Earth rotation, ground point, sun height
  passes.py      pure math: pass windows, per-ship coverage
  catalogue.py   pure: catalogue files -> pictures, pass matching, point-in-polygon
  report.py      command line (--past checks the catalogues)
  shiplog.py     ship log: data/ships.jsonl, track replay at picture time, AIS silences
  validate.py    scores predictions against real pictures at Helsinki and Bornholm
  webmap.py      packs regions, world tracks, ships, strips and picture outlines into one offline page
web/
  template.html  the map page (no outside scripts, fonts or tiles); style.css, app.js, world.js and main.js
                 are joined into it when a map is built, so the result is still one file
  land.json      Natural Earth 1:10m land cut to the Baltic
  demo_snapshot.json  saved inputs for the demo map (ship numbers replaced)
.github/workflows/pages.yml  builds the demo offline and publishes it to GitHub Pages
tests/           offline tests (no network)
tests/samples/  small real catalogue answers for the offline tests
data/            orbit and catalogue caches, previews, the ship log (git-ignored)
```

## Phases
1. **Pass prediction + report** (done)
2. **Catalogue check** (done): `report --past`, ship-in-outline check, quicklooks, `validate`
   - *2b (done):* ESA's Sentinel-1 acquisition plans (free KML files, no account, about 20 days ahead) turn "next pass" into "ESA plans a picture" or "not in ESA's plan"
3. **Offline map** (done): `webmap` writes `data/map.html` with ships, the last 48 h of real picture outlines (ship-in-outline colouring) and the next 24 h of strips; `--demo` builds the same page from a saved snapshot for GitHub Pages
4. **Global** (done): `--region` presets and `--lat/--lon`; NOAA buoys and adsb.lol aircraft outside the Baltic; NASA CMR MODIS/VIIRS; opt-in commercial radar reach on the map (aisstream skipped: it needs a key)
5. **Ship history + world view** (v0.2.0): every live run adds new Digitraffic positions to `data/ships.jsonl` (14 days kept); past passes check each ship where it was at picture time (interpolated between fixes at most 30 min apart, else its latest position, and labelled which); AIS silences of 2 h+ while we kept checking, covered by a real Sentinel-1 picture, are flagged as "possible dark ship" with the everyday reasons. The page gains a World view (ground tracks for the next 24 h worked out at build time, moved by the viewer's clock), a region switcher, passes predicted over any typed point, a live countdown, Export PNG, Copy summary, keys and a quicklook viewer. No scheduled logger: the log grows only when the tool is run

## Risks
- Predicted ≠ imaged: ESA's acquisition plans skip passes. Phase 2 shows this for past passes, and the published plans show it for upcoming Sentinel-1 passes. Plans can change at short notice (emergency requests), and Sentinel-2, Landsat and NASA have no such public plan, so their passes still say "could image".
- Past ship positions: only ships in the ship log (Digitraffic, logged by earlier runs) are replayed; the rest, and every buoy or point, use their latest position. The log has holes when the tool isn't run, and those holes are never called AIS silences.
- AIS silence is a hint, not proof: out of receiver range, a broken or switched-off transmitter, and feed outages all look the same.
- Catalogue outages: if a catalogue can't be reached (seen once on 2026-12-16 for about 20 minutes), its passes are marked "not checked" with a warning and the rest of the report and map still work; `--snapshot` refuses to save an incomplete snapshot.
- Moving ships: future passes carry each ship along its AIS course and speed for up to 3 h, then hold it there. That's a straight-line guess: a turn, a stop or a port call changes it.
- Coverage: Digitraffic covers the Baltic around Finland only, and ships can turn AIS off.
- Orbit age: predictions further out than about 3 days get less accurate, so `--hours` is capped at 72.

## Open questions
- Add a second ship feed (aisstream.io, free key) for wider coverage?
