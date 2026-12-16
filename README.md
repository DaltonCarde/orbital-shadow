# OrbitalShadow

**Which free satellite pictures cover which ships, and when the next one comes.**

Europe's Sentinel satellites and NASA/USGS's Landsat take pictures of the Earth that anyone can download for free. OrbitalShadow takes live ship positions in the Baltic Sea, works out the exact strip of ground each satellite sees as it flies over, and tells you which ships fall inside each strip, and when.

That answers questions people tracking ships ask every day: *"Is there a free radar picture of this ship from yesterday?"* and *"When does the next one come?"*

> Status: Phase 1. Live pass prediction works and is checked against ESA's real image catalogue. See [PRD.md](PRD.md).

## Does it work?

Over 14 days at two Baltic test points (Helsinki and Bornholm), it predicted **all 40 real Sentinel images** in ESA's catalogue, each one within 3 minutes. About a third of its predicted passes had no image, because ESA doesn't switch the sensors on for every pass. Phase 2 will check each pass against the catalogue and link the picture.

## Quick start

Needs Python 3.10+ and one package (`sgp4`, the standard orbit calculator).

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m orbital_shadow.report                 # next 24 h of passes over Baltic ships
.venv\Scripts\python.exe -m orbital_shadow.report --mmsi 230123456 # one ship's next pass from each satellite
.venv\Scripts\python.exe -m unittest discover tests               # offline self-tests
```

Example output:

```
Satellite    Time (UTC)        Kind     Ships covered  Notes
SENTINEL-2A  2026-12-16 09:43  optical            385  13 with too little sun
SENTINEL-1D  2026-12-16 15:32  radar              269
SENTINEL-1C  2026-12-16 16:20  radar              306
```

## How it works

| Part | File | Job |
|------|------|-----|
| Fetcher | `orbital_shadow/fetch.py` | The only part that uses the internet: orbits from CelesTrak (saved, downloaded at most once per 2 hours) and ship positions from Digitraffic |
| Satellites | `orbital_shadow/satellites.py` | Which satellites, and where each one's picture strip falls |
| Geometry | `orbital_shadow/geo.py` | Earth rotation, the ground point under a satellite, sun height |
| Passes | `orbital_shadow/passes.py` | Finds when each satellite flies near the ships, then checks each ship second by second: is it inside the strip, on the right side, with enough sun? |
| Report | `orbital_shadow/report.py` | The command you run |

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
- **Validation:** the [Copernicus Data Space](https://dataspace.copernicus.eu/) catalogue (Sentinel data is free and open) and [Earth Search](https://earth-search.aws.element84.com/v1) for Landsat.

Positions come from ship transponders (AIS). Ships can switch them off, and the feed only covers the Baltic around Finland.

## Roadmap

1. Phase 1: pass prediction and report (now)
2. Phase 2: check each pass against ESA's catalogue and link the free image
3. Phase 3: ship history, so past passes use where the ship really was
4. Phase 4: offline map of strips and ships, plus optional adsb.lol aircraft snapshots

## License

MIT for the code. The data keeps its own license (see above).
