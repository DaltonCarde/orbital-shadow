# OrbitalShadow

**Which free satellite pictures cover which ships, and when the next one comes.**

Europe's Sentinel satellites and NASA/USGS's Landsat take pictures of the Earth that anyone can download for free. OrbitalShadow takes live ship positions in the Baltic Sea, works out the exact strip of ground each satellite sees as it flies over, and tells you which ships fall inside each strip, and when.

Then it checks the real image catalogues: was a picture **actually taken** on each pass, was each ship **really inside it**, and where can you see it?

That answers questions people tracking ships ask every day: *"Is there a free radar picture of this ship from yesterday?"* and *"When does the next one come?"*

> Status: Phase 2. Pass prediction, plus a check of every past pass against the real catalogues with picture links. See [PRD.md](PRD.md).

## Does it work?

Over 14 days at two Baltic test points (Helsinki and Bornholm), it predicted **every real Sentinel picture** in ESA's catalogue, each one within 3 minutes: 40 of 40 when first checked, 38 of 38 for the window ending 2026-12-16 12:00 UTC. About a third of its predicted passes had no picture, because ESA doesn't switch the sensors on for every pass. That's why `report --past` checks every pass against the catalogue.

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

The window always ends a few hours ago, so your numbers will differ a little from these.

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
.venv\Scripts\python.exe -m unittest discover tests               # offline self-tests
```

Example output:

```
Satellite    Time (UTC)        Kind     Ships covered  Notes
SENTINEL-2A  2026-12-16 09:43  optical            385  13 with too little sun
SENTINEL-1D  2026-12-16 15:32  radar              269
SENTINEL-1C  2026-12-16 16:20  radar              306
```

### Looking back: `--past`

```
Satellite    Time (UTC)        Mode  In strip In picture  Result
SENTINEL-1D  2026-12-15 16:29  IW         141        129  imaged
    quicklook: https://catalogue.dataspace.copernicus.eu/odata/v1/Assets(114dde49-...)/$value
    browser:   https://browser.dataspace.copernicus.eu/?zoom=8&lat=59.504&lng=17.674&datasetId=S1_CDAS_IW_VVVH&...
SENTINEL-2B  2026-12-15 10:03  -          291        291  imaged
SENTINEL-2C  2026-12-16 10:23  -           84          0  picture taken, ships outside it
SENTINEL-1D  2026-12-16 15:32  -          269          -  not in the catalogue yet (too recent)
```

- **In strip:** ships the prediction put inside the picture strip.
- **In picture:** ships that really sit inside the picture's outline (its `GeoFootprint`). The real picture is often shorter or narrower than the whole strip.
- **Result:** `imaged`; `picture taken, ships outside it`; `no picture taken` (ESA left the sensor off); or `not in the catalogue yet` (Sentinel-1 shows up about 1 hour after the pass, Sentinel-2 about 2-3 hours, Landsat Level-2 about 11 days).
- **Mode:** the radar mode, IW (250 km wide, 10 m pixels) or EW (400 km wide, used near sea ice, 40 m pixels).
- **quicklook:** a small preview picture that opens without any account. `--save-previews` saves them in `data/previews/` (radar ones are PNG, camera ones JPEG).
- **browser:** opens the full picture in [Copernicus Browser](https://browser.dataspace.copernicus.eu/). It first asks you to log in or click "use anonymously" (which means accepting its cookie terms). Downloading full products needs a free Copernicus account.
- **Landsat:** yes/no plus a USGS link only. Its previews need a USGS login, and Baltic December scenes don't exist (the sun is too low).

With `--mmsi`, the past view uses the ship's position **now**. That's reliable for an anchored or moored ship and rough for one that was moving. Ship history comes in Phase 3.

## How it works

| Part | File | Job |
|------|------|-----|
| Fetcher | `orbital_shadow/fetch.py` | The only part that uses the internet: orbits from CelesTrak (saved, downloaded at most once per 2 hours), ship positions from Digitraffic, picture catalogues (saved for 1 hour), quicklooks |
| Satellites | `orbital_shadow/satellites.py` | Which satellites, and where each one's picture strip falls |
| Geometry | `orbital_shadow/geo.py` | Earth rotation, the ground point under a satellite, sun height |
| Passes | `orbital_shadow/passes.py` | Finds when each satellite flies near the ships, then checks each ship second by second: is it inside the strip, on the right side, with enough sun? |
| Catalogue | `orbital_shadow/catalogue.py` | Groups catalogue files into pictures, matches them to passes, and checks each ship against the picture's real outline |
| Report | `orbital_shadow/report.py` | The command you run |
| Validate | `orbital_shadow/validate.py` | Scores the predictions against real pictures at two test points |

### The picture strips

| Satellite | Kind | Strip on the ground | Needs sun |
|-----------|------|---------------------|-----------|
| Sentinel-1C, 1D | Radar (sees through clouds and darkness) | 213-637 km to the **right** of its path (IW and EW modes) | No |
| Sentinel-2A, 2B, 2C | Camera | 290 km, centered | 5 degrees or higher |
| Landsat 8, 9 | Camera | 185 km, centered | 15 degrees or higher (free Level-2 images) |

Radar satellites look sideways, so a ship right under one is **not** in its picture. Sentinel-1A is left out because ESA's catalogue showed no Baltic images from it in the past 30 days.

## Data sources and credits

- **Ship positions:** [Digitraffic](https://www.digitraffic.fi/en/) marine data, © Fintraffic, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Requests identify the app (never a person) and use gzip, as Digitraffic asks.
- **Orbits:** [CelesTrak](https://celestrak.org/) general perturbations data. CelesTrak updates every 2 hours and blocks IPs that download more often or keep hitting errors, so orbits are saved in `data/orbits/`. After one failed download the tool leaves CelesTrak alone for 2 hours and uses the saved copy.
- **Real pictures:** the [Copernicus Data Space](https://dataspace.copernicus.eu/) OData catalogue (Sentinel data is free and open; searching and quicklooks need no account) and [Earth Search](https://earth-search.aws.element84.com/v1) for Landsat (USGS data, public domain). Each run sends one search per satellite family and saves the answer for an hour in `data/catalogue/`, so repeat runs ask nothing.

Positions come from ship transponders (AIS). Ships can switch them off, and the feed only covers the Baltic around Finland.

## Roadmap

1. Phase 1: pass prediction and report (done)
2. Phase 2: check each pass against the catalogues and link the free picture (now)
3. Phase 3: ship history, so past passes use where the ship really was
4. Phase 4: offline map of strips and ships, plus optional adsb.lol aircraft snapshots

## License

MIT for the code. The data keeps its own license (see above).
