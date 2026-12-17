<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/brand/02-README/README-Banner-Dark-1600x400.png">
  <img src="docs/brand/02-README/README-Banner-Light-1600x400.png" alt="OrbitalShadow" width="100%">
</picture>

**Find free satellite images of ships and predict the next pass.**

[Open the interactive map](https://daltoncarde.github.io/orbital-shadow/) · [Quick start](#quick-start) · [The map](#the-map) · [How it works](#how-it-works)

Europe's Sentinel satellites, NASA/USGS's Landsat and NASA's wide-view satellites take pictures of the Earth that anyone can download for free. OrbitalShadow works out the exact strip of ground each satellite sees as it flies over, and which ships fall inside it, and when.

Then it checks the real picture catalogues: was a picture **actually taken** on each pass, was each ship **really inside it**, and where can you see it? For upcoming radar passes it also reads ESA's published plan, so you know whether the radar will be switched on.

That answers two questions people tracking ships ask every day: *"Is there a free radar picture of this ship from yesterday?"* and *"When does the next one come?"*

![The OrbitalShadow map: the list of satellite passes on the left, and on the right the Baltic Sea with a Sentinel-1C radar strip, the outlines of its real pictures and the 343 ships inside them in green](docs/demo.jpg)

*The demo map: Sentinel-1C's radar strip over the Baltic on 16 December at 16:20 UTC, the outlines of the 3 pictures ESA really took, and the 343 ships inside them. Pick Sentinel-1D at 15:32 to see how a strip and a real picture differ: its strip covered 268 ships, but its picture held 39.*

## Try it

**[Open the demo map](https://daltoncarde.github.io/orbital-shadow/)** in your browser. There's nothing to install. It replays a saved snapshot from 16 December 2026 with real ship positions, orbits and pictures for six places, and the **?** button explains how to use it.

## Quick start

You need Python 3.10 or newer. The only package is `sgp4`, the standard orbit calculator.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m orbital_shadow.webmap        # data/map.html: the live map, open it in any browser
.venv\Scripts\python.exe -m orbital_shadow.report        # the next 24 h of passes over Baltic ships, as text
.venv\Scripts\python.exe -m orbital_shadow.report --past # the last 48 h: was a picture really taken?
```

Every command and option is listed under [Commands](#commands).

## The map

`python -m orbital_shadow.webmap` writes `data/map.html`. Double-click it to open it in any browser. It's one self-contained file: no server, no map tiles, no outside scripts. Only the picture previews and the Copernicus Browser, USGS and NASA Worldview links use the internet, and only when you open them.

- **Start here:** the map opens on the latest pass that has real pictures. The **?** button opens a short guide. The top bar counts down to the next pass; click it for the summary and data sources.
- **Places:** pick a region, or type any `lat, lon`. Regions built into the page show real pictures; the others show passes **predicted** from the orbits, and the page tells you the command that checks them.
- **World view:** every free satellite's ground track and the strip it can see right now, moved by your clock (solid = can take a picture, dashed = a camera over the night side).
- **Past 48 h:** green outlines are pictures that were really taken. Green ships sat inside one; light grey ships were in a strip but not in a picture. Pick a pass to see its strip and outlines; pick it again, or press **Picture details**, for the preview and the links.
- **Next 24 h:** where each satellite can look next (orange = radar, blue = camera, lilac = wide view). For Sentinel-1, a pass says **ESA plans a picture** (and over how many ships) or **not in ESA's plan**. Other satellites have no public plan, so theirs say *upcoming*. Moving ships are counted where their course and speed take them (up to 3 hours ahead), though their dots stay where they are now.
- **Click a ship** to list every real picture it was in, its logged track, any AIS silence (amber ring) and its next strip.
- **Picture viewer:** click a preview to open it large; Previous and Next (or Left and Right) step through every picture of that pass.
- **Tools:** the **Wide view**, **Aircraft** and **Commercial radar** layers, **Export PNG** and **Copy summary**.
- **Keys:** on the map, the arrow keys move and + and - zoom; elsewhere, Left and Right step through the passes; Esc goes back to the full map.
- **Phones:** the map and the picked result sit above the pass list, and a tap near a ship picks the closest one.
- **Links:** the address keeps what you're looking at (`map.html#tampa-gulf`, `map.html#27.6,-82.8`), so a reload or a shared link opens the same view.
- **Old data:** if the map was built more than 2 hours ago, an amber line says so.

## Commands

```powershell
.venv\Scripts\python.exe -m orbital_shadow.report                  # next 24 h of passes over Baltic ships
.venv\Scripts\python.exe -m orbital_shadow.report --mmsi 230123456  # one ship's next pass from each satellite
.venv\Scripts\python.exe -m orbital_shadow.report --past             # last 48 h: was a picture really taken?
.venv\Scripts\python.exe -m orbital_shadow.report --past 24 --mmsi 230123456 --save-previews
.venv\Scripts\python.exe -m orbital_shadow.report --region strait-of-hormuz --past
.venv\Scripts\python.exe -m orbital_shadow.webmap                    # data/map.html: the live map
.venv\Scripts\python.exe -m orbital_shadow.webmap --regions all      # every place in one page, real pictures for each
.venv\Scripts\python.exe -m orbital_shadow.webmap --lat 27.6 --lon -82.8   # data/map-custom.html around any point
.venv\Scripts\python.exe -m orbital_shadow.webmap --demo             # data/demo_map.html from the saved snapshot, no internet
.venv\Scripts\python.exe -m orbital_shadow.shiplog --every 10        # log Baltic ship positions every 10 min (Ctrl+C stops)
.venv\Scripts\python.exe -m orbital_shadow.validate                  # score the predictions against real pictures
.venv\Scripts\python.exe -m unittest discover tests                  # offline self-tests
```

Example output of `report`:

```
Satellite        Time (UTC)        Kind     Ships covered  Notes
SENTINEL-2A      2026-12-16 09:43  optical            385  13 with too little sun
SENTINEL-1D      2026-12-16 15:32  radar              269
SENTINEL-1C      2026-12-16 16:20  radar              306
```

### Places: `--region`, `--regions` and `--lat/--lon`

The orbits and the picture catalogues cover the whole Earth, so every command takes a place:

| `--region` | Area | Targets |
|---|---|---|
| `baltic` (default) | Baltic Sea | live ships from Digitraffic |
| `tampa-gulf` | Tampa Bay and the eastern Gulf of Mexico | NOAA buoys and stations (26) |
| `english-channel` | English Channel | NOAA buoys and stations (7) |
| `strait-of-hormuz` | Strait of Hormuz | the area's centre point |
| `panama` | Panama Canal approaches | the area's centre point |
| `south-china-sea` | South China Sea | the area's centre point |

`--regions A,B` (or `all`) puts more places in the same map page. `--lat 27.6 --lon -82.8` looks at a box reaching 150 km each way around that point instead. It must lie within 80 degrees of the equator and away from the date line (longitude 180), where the map can't wrap around.

Only the Baltic has a free ship feed that needs no key. Elsewhere the passes are checked against NOAA's buoys and weather stations (counts as of 2026-12-16), or the area's centre point where NOAA has none. Buoys don't move, so they make good fixed points: a real picture outline either covers one or it doesn't.

Outside the Baltic, the map also draws live aircraft from adsb.lol (purple rings). They are **never counted**: a plane flies about 15 km a minute, so where it is now says nothing about a picture taken hours ago or hours from now. They only show what is in the air under a strip that is overhead right now.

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
- **In picture:** ships that really sit inside the picture's outline. The real picture is often shorter or narrower than the whole strip.
- **Result:** `imaged`; `picture taken, ships outside it`; `no picture taken` (the sensor was off); `not in the catalogue yet` (Sentinel-1 arrives about 1 hour after the pass in European waters but can take up to 24 hours elsewhere, Sentinel-2 about 2-3 hours, Landsat about 11 days); or `not checked` when a catalogue couldn't be reached.
- **Mode:** the radar mode, IW (250 km wide, 10 m pixels) or EW (400 km wide, used near sea ice, 40 m pixels).
- **quicklook:** a small preview that opens without any account. `--save-previews` saves them in `data/previews/`.
- **browser:** opens the full picture in [Copernicus Browser](https://browser.dataspace.copernicus.eu/). It first asks you to log in or click "use anonymously" (which means accepting its cookie terms). Downloading full products needs a free Copernicus account.
- **Landsat:** yes or no, plus a USGS link. Its previews need a USGS login.

### Ship history and AIS silence

Every live `report` or `webmap` run in the Baltic, and every `shiplog` check, adds the new ship positions to `data/ships.jsonl`, keeping 14 days. Past passes then check each ship **where it was when the satellite flew over**, on a straight line between the two positions around that moment (if they are at most 30 minutes apart). So a ship that has since sailed away still counts for the passes it was under. The "Position used" column says which: `interpolated track`, or `latest position` when the log doesn't know.

The map also flags **AIS silence**: a ship that sent no position for 2 hours or more *while we kept checking*, during which a real Sentinel-1 radar picture covered its last (or next) known spot. That's labelled "possible dark ship", not proof: ships also go quiet out of receiver range, or with a broken or switched-off transmitter.

Nothing runs in the background by itself. To build up a history, leave `shiplog --every 10` running in a terminal for a few hours. Checking every 20 minutes or less matters: a longer gap is our hole, not the ship's, so it is never called an AIS silence.

### Wide-view satellites: MODIS and VIIRS

NASA's Aqua (MODIS) and NOAA-20 and NOAA-21 (VIIRS) see a strip 2300-3000 km wide, so each covers any spot about twice a day. They are checked against [NASA CMR](https://cmr.earthdata.nasa.gov/search/), and each real picture links to [NASA Worldview](https://worldview.earthdata.nasa.gov/), which opens the true-colour view of that moment with no login.

Their pixels are 375 m to 1 km wide, so most ships are smaller than one pixel. They show clouds, sea ice, smoke and big slicks, which tells you whether a sharp Sentinel or Landsat picture had a chance. So the headline counts only the sharp pictures, and **Wide view** (in Tools) adds these passes to the list. Terra and Suomi NPP are left out: NASA's catalogue had no pictures from either over Tampa in the 36 hours to 2026-12-16 12:00 UTC.

### Commercial radar reach: `--commercial` (map only)

`python -m orbital_shadow.webmap --region tampa-gulf --commercial` adds the next 24 h of passes by about 80 commercial radar satellites from ICEYE, Capella and Umbra. They stay hidden until you press **Commercial radar**, and each is marked **potential reach**: the pink dotted strip shows how far that satellite *could* look. It is never a confirmed picture: these companies take pictures to order and their catalogues need an account. They never count towards the headline numbers.

## Does it work?

Over 14 days at two Baltic test points (Helsinki and Bornholm), it predicted **every real Sentinel picture** in ESA's catalogue (Sentinel-1 within 3 minutes, Sentinel-2 on the same pass): 40 of 40 when first checked, 38 of 38 for the window ending 2026-12-16 12:00 UTC. At the Strait of Hormuz it predicted 4 of 4 over the 7 days to 2026-12-16. About a third of the predicted passes had no picture, because ESA doesn't switch the sensors on for every pass. That's why every past pass is checked against the catalogue.

Check it yourself (about 20 seconds, four catalogue searches; `--lat` and `--lon` score any other spot):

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

The window always ends a while ago, so your numbers will differ a little from these. Sentinel-2 files carry the start time of their whole recording, which can begin far away, so a Sentinel-2 picture counts if the pass comes up to 45 minutes after that time. A satellite can't pass the same spot twice in 45 minutes, so this can't match the wrong pass.

## How it works

| Part | File | Job |
|------|------|-----|
| Fetcher | `orbital_shadow/fetch.py` | The only part that uses the internet: orbits, ship positions, buoys, aircraft, picture catalogues, ESA's radar plans and previews, each saved and reused |
| Satellites | `orbital_shadow/satellites.py` | Which satellites, and where each one's picture strip falls |
| Geometry | `orbital_shadow/geo.py` | Earth rotation, the ground point under a satellite, sun height |
| Passes | `orbital_shadow/passes.py` | Finds when each satellite flies near the ships, then checks each ship second by second: inside the strip, on the right side, with enough sun? |
| Catalogue | `orbital_shadow/catalogue.py` | Groups catalogue files into pictures, matches them to passes, checks each ship against the real outline, and reads ESA's plans |
| Places | `orbital_shadow/regions.py` | The preset areas and what to watch in each |
| Report | `orbital_shadow/report.py` | The text report |
| Ship log | `orbital_shadow/shiplog.py` | Saves ship positions, replays where a ship was at picture time, finds AIS silences |
| Validate | `orbital_shadow/validate.py` | Scores the predictions against real pictures |
| Map | `orbital_shadow/webmap.py` + `web/` | Packs places, world tracks, ships, strips and real outlines into one offline HTML page |

### The picture strips

| Satellite | Kind | Strip on the ground | Needs sun |
|-----------|------|---------------------|-----------|
| Sentinel-1C, 1D | Radar (sees through clouds and darkness) | 213-637 km to the **right** of its path (IW and EW modes) | No |
| Sentinel-2A, 2B, 2C | Camera | 290 km, centred | 5 degrees or higher |
| Landsat 8, 9 | Camera | 185 km, centred | 15 degrees or higher |
| Aqua (MODIS) | Wide-view camera, 1 km pixels | 2330 km, centred | No (heat bands work at night) |
| NOAA-20, NOAA-21 (VIIRS) | Wide-view camera, 375 m pixels | 3040 km, centred | No |
| ICEYE, Capella, Umbra (`--commercial`) | Commercial radar, **potential reach only** | Up to about 600 km on either side | No |

Radar satellites look sideways, so a ship right under one is **not** in its picture. Sentinel-1A is left out because ESA's catalogue showed no Baltic pictures from it in the past 30 days.

The demo page on GitHub Pages is rebuilt from `web/demo_snapshot.json` on every push, only after the self-tests pass (`.github/workflows/pages.yml`). `webmap --snapshot` refreshes that snapshot from live data.

## Data sources and credits

- **Ship positions:** [Digitraffic](https://www.digitraffic.fi/en/) marine data, © Fintraffic, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Requests identify the app (never a person) and use gzip, as Digitraffic asks. The feed covers the Baltic around Finland, and ships can switch their transponders (AIS) off.
- **Orbits:** [CelesTrak](https://celestrak.org/). CelesTrak blocks computers that download more often than every 2 hours or keep hitting errors, so orbits are saved in `data/orbits/`, and after a failed download the tool leaves CelesTrak alone for 2 hours.
- **Real pictures:** the [Copernicus Data Space](https://dataspace.copernicus.eu/) catalogue (Sentinel data is free and open; searching and previews need no account) and [Earth Search](https://earth-search.aws.element84.com/v1) for Landsat (USGS data, public domain). Answers are saved for an hour in `data/catalogue/`.
- **Radar plans:** ESA's [Sentinel-1 acquisition plans](https://sentinels.copernicus.eu/copernicus/sentinel-1/acquisition-plans): free files, no account, about 20 days ahead, saved in `data/plans/`. The list is asked at most twice a day, and after a failure ESA is left alone for an hour.
- **Wide-view pictures:** [NASA CMR](https://cmr.earthdata.nasa.gov/search/) and [NASA Worldview](https://worldview.earthdata.nasa.gov/). NASA data is free and open.
- **Buoys and stations:** NOAA's [National Data Buoy Center](https://www.ndbc.noaa.gov/) (public domain), saved for a day in `data/targets/`.
- **Aircraft:** [adsb.lol](https://adsb.lol), community-run, under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Keyless use has a small daily limit per computer, so each map build asks once, the answer is reused for 5 minutes, and after a refusal adsb.lol is left alone for an hour. The point sent is rounded to 0.1 degree (about 11 km).
- **Coastline:** [Natural Earth](https://www.naturalearthdata.com/) (public domain): 1:10m for the Baltic in `web/land.json`, 1:50m elsewhere in `web/land_world.json`.
- **Artwork:** the banner and icons in `docs/brand/` contain modified Copernicus Sentinel data (2026) and Digitraffic positions; the orbit drawn in them is decorative.

If a source can't be reached, the tool says so and carries on with what it has: passes it couldn't check are marked "not checked", and saved copies are used where there are any.

## Roadmap

1. Pass prediction and report (done)
2. Check each pass against the catalogues and link the free picture (done)
3. Offline map of ships, strips and real picture outlines, with a demo on GitHub Pages (done)
4. Anywhere on Earth: NOAA buoys, adsb.lol aircraft, NASA MODIS/VIIRS, commercial radar reach (done)
5. Ship history replayed at picture time, AIS silence under radar pictures, World view (done, v0.2.0)
6. ESA's radar plans, moving ships carried forward, all six places in the demo, and a redesigned map (done, not yet released)

See [PRD.md](PRD.md) for the full plan.

## License

MIT for the code. The data keeps its own license (see above).
