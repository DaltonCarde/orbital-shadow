<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/brand/02-README/README-Banner-Dark-1600x400.png">
  <img src="docs/brand/02-README/README-Banner-Light-1600x400.png" alt="OrbitalShadow" width="100%">
</picture>

**Find free satellite images of ships and predict the next pass.**

[Open the interactive map](https://daltoncarde.github.io/orbital-shadow/) · [Quick start](#quick-start) · [How it works](#how-it-works)

Europe's Sentinel satellites and NASA/USGS's Landsat take pictures of the Earth that anyone can download for free. OrbitalShadow takes live ship positions in the Baltic Sea, works out the exact strip of ground each satellite sees as it flies over, and tells you which ships fall inside each strip, and when.

Then it checks the real image catalogues: was a picture **actually taken** on each pass, was each ship **really inside it**, and where can you see it?

That answers questions people tracking ships ask every day: *"Is there a free radar picture of this ship from yesterday?"* and *"When does the next one come?"*

> Status: v0.2.0 (Phase 5). Pass prediction, a check of every past pass against the real catalogues, ship tracks replayed at picture time, and an offline map with a live World view. See [PRD.md](PRD.md).

![OrbitalShadow map: the list of satellite passes on the left, and on the right the Baltic Sea with a Sentinel-1C radar strip, the outlines of its real pictures and the 343 ships inside them in green](docs/demo.jpg)

*The demo map (`python -m orbital_shadow.webmap --demo`). The faint outlines are pictures ESA really took over the Baltic in the 48 hours before 16 Dec 18:33 UTC; every ship sat inside at least one. The top bar switches to the World view or to Tampa, and counts down to the next pass. Pick a pass to see how a strip and its real pictures differ: Sentinel-1D's strip covered 268 ships, but its real picture held only 41.*

**[Try the demo map in your browser](https://daltoncarde.github.io/orbital-shadow/)**: nothing to install. (The link works once the repository is on GitHub with Pages turned on.)

## Does it work?

Over 14 days at two Baltic test points (Helsinki and Bornholm), it predicted **every real Sentinel picture** in ESA's catalogue (Sentinel-1 within 3 minutes, Sentinel-2 on the same pass): 40 of 40 when first checked, 38 of 38 for the window ending 2026-12-16 12:00 UTC. About a third of its predicted passes had no picture, because ESA doesn't switch the sensors on for every pass. That's why `report --past` checks every pass against the catalogue.

Check it yourself (about 20 seconds, four catalogue searches):

```powershell
.venv\Scripts\python.exe -m orbital_shadow.validate
```

```
Point     Family      Passes With a picture Real pictures Predicted
Helsinki  SENTINEL-1      18             14            14        14
Helsinki  SENTINEL-2       8              5             5         5
Bornholm  SENTINEL-1      20             10            10        10
Bornholm  SENTINEL-2       9              9             9         9
```

The window always ends a few hours ago, so your numbers will differ a little from these. Score any other spot with `--lat` and `--lon`. At the Strait of Hormuz (26.0 N, 56.5 E) it predicted 4 of 4 real pictures over the 7 days to 2026-12-16.

Sentinel-2 files carry the start time of their whole recording, which can begin far away: 9 minutes before the pass at Hormuz. So a Sentinel-2 picture counts if the pass comes up to 45 minutes after that time. A satellite can't pass the same spot twice in 45 minutes, so this can't match the wrong pass.

## Quick start

Needs Python 3.10+ and one package (`sgp4`, the standard orbit calculator).

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m orbital_shadow.report                 # next 24 h of passes over Baltic ships
.venv\Scripts\python.exe -m orbital_shadow.report --mmsi 230123456 # one ship's next pass from each satellite
.venv\Scripts\python.exe -m orbital_shadow.report --past            # last 48 h: was a picture really taken?
.venv\Scripts\python.exe -m orbital_shadow.report --past 24 --mmsi 230123456 --save-previews
.venv\Scripts\python.exe -m orbital_shadow.validate                 # score predictions against real pictures
.venv\Scripts\python.exe -m orbital_shadow.webmap                   # data/map.html: the live offline map
.venv\Scripts\python.exe -m orbital_shadow.webmap --demo            # data/demo_map.html from the saved snapshot, no internet
.venv\Scripts\python.exe -m orbital_shadow.report --region strait-of-hormuz --past   # another preset area
.venv\Scripts\python.exe -m orbital_shadow.webmap --lat 27.6 --lon -82.8            # data/map-custom.html around any point
.venv\Scripts\python.exe -m orbital_shadow.webmap --regions tampa-gulf,panama       # more regions in the same page
.venv\Scripts\python.exe -m orbital_shadow.webmap --regions all                     # every preset, real pictures for each
.venv\Scripts\python.exe -m orbital_shadow.shiplog                # save one check of Baltic ship positions
.venv\Scripts\python.exe -m unittest discover tests               # offline self-tests
```

Example output:

```
Satellite        Time (UTC)        Kind     Ships covered  Notes
SENTINEL-2A      2026-12-16 09:43  optical            385  13 with too little sun
SENTINEL-1D      2026-12-16 15:32  radar              269
SENTINEL-1C      2026-12-16 16:20  radar              306
```

### Anywhere on Earth: `--region` and `--lat/--lon`

The orbits and the picture catalogues are global, so every command takes an area:

| `--region` | Area | Targets |
|---|---|---|
| `baltic` (default) | Baltic Sea | live ships from Digitraffic |
| `tampa-gulf` | Tampa Bay and the eastern Gulf of Mexico | NOAA buoys and stations (26), plus live aircraft on the map |
| `english-channel` | English Channel | NOAA buoys and stations (7), plus live aircraft on the map |
| `strait-of-hormuz` | Strait of Hormuz | the area's centre point, plus live aircraft on the map |
| `panama` | Panama Canal approaches | the area's centre point, plus live aircraft on the map |

`--lat 27.6 --lon -82.8` looks at a box reaching 150 km each way around that point instead. It must lie within 80 degrees of the equator and away from the date line (longitude 180), where the map can't wrap around.

Only the Baltic has a free ship feed that needs no key. Elsewhere the passes are checked against NOAA's buoys and weather stations (counts as of 2026-12-16), or the area's centre point where NOAA has none. Buoys don't move, so they are good fixed points: a real picture outline either covers one or it doesn't.

Outside the Baltic, the map also draws live aircraft from adsb.lol (purple rings). They are **never counted**: a plane flies about 15 km a minute, so where it is now says nothing about a picture taken hours ago, or one taken hours from now. They show what is in the air under a strip that is overhead right now. The map draws the coastline from Natural Earth's 1:50m world file, cut to about 1500 km around the area.

### Wide-view satellites: MODIS and VIIRS

NASA's Aqua (MODIS) and NOAA-20 and NOAA-21 (VIIRS) see a strip 2300-3000 km wide, so each covers any spot on Earth about twice a day. They are checked against [NASA CMR](https://cmr.earthdata.nasa.gov/search/), NASA's free, keyless catalogue, and each real picture gets a link to [NASA Worldview](https://worldview.earthdata.nasa.gov/), which opens the true-colour view of that moment with no login.

Their pixels are 375 m (VIIRS) to 1 km (MODIS) wide, so most ships are smaller than one pixel. They show clouds, sea ice, smoke and big slicks, which tells you whether a sharp Sentinel or Landsat picture had a chance. So the map's headline counts only the sharp pictures, and its "Wide view" switch (in Tools) adds the MODIS/VIIRS passes to the list. Their heat bands work at night, so night passes count too (a night true-colour view in Worldview is dark).

Left out: Terra (MODIS) and Suomi NPP (VIIRS). NASA's catalogue had no pictures from either over Tampa in the 36 hours to 2026-12-16 12:00 UTC.

### Commercial radar reach: `--commercial` (map only)

`python -m orbital_shadow.webmap --region tampa-gulf --commercial` adds the next 24 h of passes by about 80 commercial radar satellites from ICEYE, Capella and Umbra (orbits from CelesTrak). On the map they stay hidden until you press **Commercial radar**, and each one is marked **potential reach**: the pink dotted strip shows how far that satellite *could* look (out to about 45 degrees incidence, on either side). It is never a confirmed picture: these companies take pictures to order, their catalogues need an account, and whether a picture was taken is not public. They never count towards the headline numbers.

### Looking back: `--past`

```
Satellite        Time (UTC)        Mode  In strip In picture  Result
SENTINEL-1D      2026-12-15 16:29  IW         141        129  imaged
    quicklook: https://catalogue.dataspace.copernicus.eu/odata/v1/Assets(114dde49-...)/$value
    browser:   https://browser.dataspace.copernicus.eu/?zoom=8&lat=59.504&lng=17.674&datasetId=S1_CDAS_IW_VVVH&...
SENTINEL-2B      2026-12-15 10:03  -          291        291  imaged
SENTINEL-2C      2026-12-16 10:23  -           84          0  picture taken, ships outside it
SENTINEL-1D      2026-12-16 15:32  -          269          -  not in the catalogue yet (too recent)
```

- **In strip:** ships the prediction put inside the picture strip.
- **In picture:** ships that really sit inside the picture's outline (its `GeoFootprint`). The real picture is often shorter or narrower than the whole strip.
- **Result:** `imaged`; `picture taken, ships outside it`; `no picture taken` (ESA left the sensor off); or `not in the catalogue yet` (Sentinel-1 shows up about 1 hour after the pass in European waters but can take up to 24 hours elsewhere, Sentinel-2 about 2-3 hours, Landsat Level-2 about 11 days).
- **Mode:** the radar mode, IW (250 km wide, 10 m pixels) or EW (400 km wide, used near sea ice, 40 m pixels).
- **quicklook:** a small preview picture that opens without any account. `--save-previews` saves them in `data/previews/` (radar ones are PNG, camera ones JPEG).
- **browser:** opens the full picture in [Copernicus Browser](https://browser.dataspace.copernicus.eu/). It first asks you to log in or click "use anonymously" (which means accepting its cookie terms). Downloading full products needs a free Copernicus account.
- **Landsat:** yes/no plus a USGS link only. Its previews need a USGS login, and Baltic December scenes don't exist (the sun is too low).

### Ship history and AIS silence

Every live `report` or `webmap` run in the Baltic (and `python -m orbital_shadow.shiplog`) adds the new ship positions to `data/ships.jsonl`, keeping 14 days. Past passes then check each ship **where it was when the satellite flew over**, on a straight line between the two positions around that moment (if they are at most 30 minutes apart). That decides both whether the ship was in the strip and whether it was inside the real picture, so a ship that has since sailed away still counts for the passes it was under. The "Position used" column says which: `interpolated track`, or `latest position` when the log doesn't know.

The map also flags **AIS silence**: a ship that sent no position for 2 hours or more *while we kept checking*, during which a real Sentinel-1 radar picture covered its last (or next) known spot. That's labelled "possible dark ship", not proof: ships also go quiet out of receiver range, or with a broken or switched-off transmitter. Open the radar picture and look near its last spot.

The log only grows when you run the tool: nothing runs in the background by itself. To build up a history, leave this running in a terminal for a few hours (Ctrl+C stops it):

```powershell
.venv\Scripts\python.exe -m orbital_shadow.shiplog --every 10
```

Checking every 20 minutes or less matters: a longer gap is our hole, not the ship's, so it is never called an AIS silence.

## The map

`python -m orbital_shadow.webmap` writes `data/map.html`. Double-click to open it in any browser. It's one self-contained file: no server, no map tiles, no outside scripts. Only the quicklook pictures and the "Open in Copernicus Browser", USGS and NASA Worldview links use the internet, and only when you open them.

- **Region switcher:** World, the bundled regions (real pictures), and the other presets, which show passes **predicted** over their centre (not checked against the catalogues; the page tells you the command that checks them). Type any `lat, lon` to get the same for that point.
- **World view:** every free satellite's ground track and the strip it can see right now, moved by your clock (solid = can take a picture, dashed = a camera over the night side). The tracks are worked out when the map is built and last 24 hours.
- **Start here:** the map opens on the latest pass that has real pictures. The **?** button opens a short guide. The status line at the top counts down to the next pass; the demo replays from the moment it was saved ("Demo replay"). Click it for the summary and data sources.
- **Last 48 h tab:** green outlines are pictures ESA really took. Ships inside one are green; light gray ships were in a strip but not in a picture. Pick a pass from the list to see its strip and outlines; pick it again (or **Picture details**) for the quicklook and the links. The × or Esc goes back to the full map.
- **Next 24 h tab:** where each satellite can look next (orange = radar, blue = camera, lilac = wide view, pink dotted = commercial radar reach with `--commercial`). For Sentinel-1, ESA publishes its plan: a radar pass says **ESA plans a picture** (and over how many ships) or **not in ESA's plan**. Other satellites have no public plan, so theirs just say *upcoming*. Moving ships are counted where their course and speed take them (for up to 3 hours, then held there), though their dots stay where they are now. A pass overhead right now pulses (not if your system asks for reduced motion).
- **Click a ship** to list every real picture it was in (and which position was used), its logged track as a dashed line, any AIS silence (amber ring), and its next strip.
- **Quicklooks:** click one to open a large viewer; Previous/Next (or Left/Right) step through every picture piece of that pass.
- **Tools menu:** **Wide view**, **Aircraft** and **Commercial radar** layers, **Export PNG** (saves the map as a picture) and **Copy summary** (copies the headline sentence).
- **Keys:** on the map, the arrow keys move and + and - zoom; elsewhere, Left and Right step through the passes; Esc clears the selection and resets the zoom. The page fits phone screens too: the map and the picked result sit above the pass list, and a tap near a ship picks the closest one.
- **Links:** the address keeps what you're looking at (`map.html#tampa-gulf`, `map.html#27.6,-82.8`), so a reload or a shared link opens the same view.
- **Aircraft:** the Aircraft switch in Tools hides or shows them where there are many (Tampa has about 300).
- **Old data warning:** if the map was built more than 2 hours ago, an amber line says so.
- **Demo:** `--demo` builds `data/demo_map.html` from `web/demo_snapshot.json`: a saved snapshot from 2026-12-16 with the Baltic (real ship positions and their logged tracks, ship numbers replaced by 1, 2, 3...) and Tampa (NOAA stations and adsb.lol aircraft, numbered A1, A2...), real orbits and real ESA, USGS and NASA pictures. GitHub Actions publishes it to Pages on every push (`.github/workflows/pages.yml`). `--snapshot` refreshes the snapshot from live data.

## How it works

| Part | File | Job |
|------|------|-----|
| Fetcher | `orbital_shadow/fetch.py` | The only part that uses the internet: orbits from CelesTrak (saved, downloaded at most once per 2 hours), ship positions from Digitraffic, picture catalogues (saved for 1 hour), quicklooks |
| Satellites | `orbital_shadow/satellites.py` | Which satellites, and where each one's picture strip falls |
| Geometry | `orbital_shadow/geo.py` | Earth rotation, the ground point under a satellite, sun height |
| Passes | `orbital_shadow/passes.py` | Finds when each satellite flies near the ships, then checks each ship second by second: is it inside the strip, on the right side, with enough sun? |
| Catalogue | `orbital_shadow/catalogue.py` | Groups catalogue files into pictures, matches them to passes, and checks each ship against the picture's real outline |
| Report | `orbital_shadow/report.py` | The command you run |
| Ship log | `orbital_shadow/shiplog.py` | Saves ship positions, replays where a ship was at picture time, finds AIS silences |
| Validate | `orbital_shadow/validate.py` | Scores the predictions against real pictures at two test points |
| Map | `orbital_shadow/webmap.py` + `web/` (`template.html`, `style.css`, `app.js`, `world.js`, `main.js`) | Packs regions, world tracks, ships, strips and real picture outlines into one offline HTML page |

### The picture strips

| Satellite | Kind | Strip on the ground | Needs sun |
|-----------|------|---------------------|-----------|
| Sentinel-1C, 1D | Radar (sees through clouds and darkness) | 213-637 km to the **right** of its path (IW and EW modes) | No |
| Sentinel-2A, 2B, 2C | Camera | 290 km, centered | 5 degrees or higher |
| Landsat 8, 9 | Camera | 185 km, centered | 15 degrees or higher (free Level-2 images) |
| Aqua (MODIS) | Wide-view camera, 1 km pixels | 2330 km, centered | No (heat bands work at night) |
| NOAA-20, NOAA-21 (VIIRS) | Wide-view camera, 375 m pixels | 3040 km, centered | No |
| ICEYE, Capella, Umbra (`--commercial`) | Commercial radar, **potential reach only** | Up to about 600 km on either side | No |

Radar satellites look sideways, so a ship right under one is **not** in its picture. Sentinel-1A is left out because ESA's catalogue showed no Baltic images from it in the past 30 days.

## Data sources and credits

- **Ship positions:** [Digitraffic](https://www.digitraffic.fi/en/) marine data, © Fintraffic, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Requests identify the app (never a person) and use gzip, as Digitraffic asks.
- **Orbits:** [CelesTrak](https://celestrak.org/) general perturbations data. CelesTrak updates every 2 hours and blocks IPs that download more often or keep hitting errors, so orbits are saved in `data/orbits/`. After one failed download the tool leaves CelesTrak alone for 2 hours and uses the saved copy.
- **Real pictures:** the [Copernicus Data Space](https://dataspace.copernicus.eu/) OData catalogue (Sentinel data is free and open; searching and quicklooks need no account) and [Earth Search](https://earth-search.aws.element84.com/v1) for Landsat (USGS data, public domain). Each run sends one search per satellite family and saves the answer for an hour in `data/catalogue/`, so repeat runs ask nothing. If a catalogue can't be reached, its passes are marked "not checked" and everything else still works.

- **Radar plans:** ESA's [Sentinel-1 acquisition plans](https://sentinels.copernicus.eu/copernicus/sentinel-1/acquisition-plans): free KML files, no account, about 20 days ahead. The list is asked at most twice a day, and each plan file (a few MB) is downloaded once and saved in `data/plans/`. If ESA can't be reached, upcoming passes just say *upcoming*.
- **Wide-view pictures:** [NASA CMR](https://cmr.earthdata.nasa.gov/search/) (Aqua MODIS `MYD021KM`, NOAA-20 and NOAA-21 VIIRS `VJ102IMG`/`VJ202IMG`) and [NASA Worldview](https://worldview.earthdata.nasa.gov/) links. NASA data is free and open.
- **Buoys and stations:** NOAA's [National Data Buoy Center](https://www.ndbc.noaa.gov/) list of active stations (US government data, public domain), saved for a day in `data/targets/`; if NOAA can't be reached, the saved list is used.
- **Aircraft:** [adsb.lol](https://adsb.lol), community-run, data under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Keyless use has a small daily limit per computer (shared with any other tool you run, such as Ionosphere-X), so each map build asks once and the answer is reused for 5 minutes. If adsb.lol says no, the map is built without aircraft and adsb.lol isn't asked again for an hour. The centre sent to adsb.lol is rounded to 0.1 degree (about 11 km), so a point you type is never sent exactly.
- **Coastline:** [Natural Earth](https://www.naturalearthdata.com/) land (public domain). Baltic: 1:10m, cut to 52-68.5 N, 6-37 E, thinned to about 1 km and rounded to 0.01 degree in `web/land.json` (112 KB). Elsewhere: 1:50m, thinned to about 5 km in `web/land_world.json` (296 KB), cut to the area when a map is built.

Positions come from ship transponders (AIS). Ships can switch them off, and the feed only covers the Baltic around Finland.

## Roadmap

1. Phase 1: pass prediction and report (done)
2. Phase 2: check each pass against the catalogues and link the free picture (done)
3. Phase 3: offline map of ships, strips and real picture outlines, with a demo on GitHub Pages (done)
4. Phase 4: anywhere on Earth (`--region`, `--lat/--lon`), NOAA buoys and adsb.lol aircraft, NASA MODIS/VIIRS, commercial radar reach (done)
5. Phase 5 (v0.2.0): ship history replayed at picture time, AIS silence under radar pictures, World view and region switcher (now)

## License

MIT for the code. The data keeps its own license (see above).
