"""Ship history: a compact log of every ship-feed check, so past passes can use where each ship really was.

    python -m orbital_shadow.shiplog              save one snapshot of the Baltic ship feed to data/ships.jsonl
    python -m orbital_shadow.shiplog --every 10   keep saving one every 10 minutes until you press Ctrl+C

Every live run of the report or the map also saves one. Each line is one check of the feed:
{"t": when we asked, "fixes": [[mmsi, position time, lat, lon, speed], ...]}, holding only ships that sent a new
position since the last check. An empty line still matters: it proves we were watching. Lines older than 14 days
are dropped. Digitraffic keeps no history, so the log only knows what happened since you started running it.
"""
import argparse
import json
import os
import sys
import time
from bisect import bisect_left
from pathlib import Path

LOG_PATH = Path(__file__).resolve().parent.parent / "data" / "ships.jsonl"
KEEP_S = 14 * 86400
MAX_SPAN_S = 1800  # interpolate only between fixes at most 30 min apart: further, a ship can turn or stop
SILENCE_S = 2 * 3600  # an AIS silence: no new position for 2 h or more...
MAX_HOLE_S = 1500  # ...while we checked the feed at least every 25 min (else it is our gap, not the ship's)


def load(path=None):
    """The saved checks, oldest first. Unreadable lines are reported and left out."""
    path = path or LOG_PATH
    if not path.exists():
        return []
    polls = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        try:
            poll = json.loads(line)
            if not isinstance(poll, dict) or not isinstance(poll.get("t"), (int, float)) \
                    or not isinstance(poll.get("fixes"), list):
                raise ValueError("missing t or fixes")
            if not all(isinstance(f, list) and len(f) >= 4 for f in poll["fixes"]):
                raise ValueError("a position has too few fields")
            polls.append(poll)
        except ValueError as err:
            print(f"warning: {path.name} line {n} is unreadable and was skipped ({err})", file=sys.stderr)
    return sorted(polls, key=lambda p: p["t"])


def record(ships, now=None, path=None):
    """Add one check of the feed (fetch.ships() output), drop checks older than 14 days; return the new line."""
    if not ships:  # an empty answer is a feed problem, not a check: logging it would make old fixes look silent
        raise ValueError("the feed sent no ship positions; nothing logged")
    now = time.time() if now is None else now
    path = path or LOG_PATH
    polls = [p for p in load(path) if p["t"] >= now - KEEP_S]
    last = {}
    for p in polls:
        for f in p["fixes"]:
            last[f[0]] = max(last.get(f[0], f[1]), f[1])
    poll = {"t": round(now), "fixes": [[s["mmsi"], round(s["time"]), round(s["lat"], 4), round(s["lon"], 4), s["sog"]]
                                       for s in ships if round(s["time"]) > last.get(s["mmsi"], -1)]}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(p, separators=(",", ":")) + "\n" for p in polls + [poll]), encoding="utf-8")
    os.replace(tmp, path)  # whole file or nothing: a crash mid-write can't leave half a line
    return poll


def tracks(polls):
    """{mmsi: [(time, lat, lon), ...] oldest first} and the sorted times we checked the feed."""
    out = {}
    for p in polls:
        for mmsi, t, lat, lon, *_ in p["fixes"]:
            out.setdefault(mmsi, {})[t] = (t, lat, lon)
    return {m: sorted(fixes.values()) for m, fixes in out.items()}, [p["t"] for p in polls]


def position_at(track, t):
    """(lat, lon) at time t, on a straight line between the two fixes around it; None if they are too far apart."""
    if not track:
        return None
    i = bisect_left(track, (t,))
    if i < len(track) and track[i][0] == t:
        return track[i][1:]
    if i == 0 or i == len(track):
        return None  # before the first or after the last fix: no track there
    (t0, lat0, lon0), (t1, lat1, lon1) = track[i - 1], track[i]
    if t1 - t0 > MAX_SPAN_S:
        return None
    f = (t - t0) / (t1 - t0)
    # shortcut: straight lines in degrees, fine for fixes minutes apart; not across the date line (no feed there)
    return round(lat0 + f * (lat1 - lat0), 4), round(lon0 + f * (lon1 - lon0), 4)


def replay(polls):
    """where(ship, when) for catalogue.check: the ship's interpolated position at that moment, or None."""
    known, _ = tracks(polls)
    return lambda ship, when: position_at(known.get(ship["mmsi"]), when.timestamp())


def watched(t0, t1, poll_times):
    """Did we check the feed all the way from t0 to t1, never leaving a hole over MAX_HOLE_S?"""
    inside = [t for t in poll_times if t0 < t < t1]
    if not poll_times or poll_times[-1] < t1:
        return False
    marks = [t0] + inside + [t1]
    return all(b - a <= MAX_HOLE_S for a, b in zip(marks, marks[1:]))


def silences(track, poll_times):
    """AIS silences of one ship: [(last fix, next fix or None if still silent)], each 2 h+ while we watched."""
    out = [(a, b) for a, b in zip(track, track[1:]) if b[0] - a[0] >= SILENCE_S and watched(a[0], b[0], poll_times)]
    if track and poll_times and poll_times[-1] - track[-1][0] >= SILENCE_S \
            and watched(track[-1][0], poll_times[-1], poll_times):
        out.append((track[-1], None))
    return out


def main(argv=None):
    from orbital_shadow import fetch  # here, so the log itself works without the network modules
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--every", type=int, metavar="MINUTES",
                        help="keep logging every MINUTES (5-20) until Ctrl+C; 20 or less keeps AIS silences visible")
    args = parser.parse_args(argv)
    if args.every is not None and not 5 <= args.every <= 20:
        parser.error("--every must be between 5 and 20 minutes")  # faster wastes Digitraffic's time; slower leaves holes
    try:
        while True:
            try:
                poll = record(fetch.ships())
                print(f"{time.strftime('%H:%M')} saved {len(poll['fixes'])} new positions to {LOG_PATH}")
            except (*fetch.NETWORK_ERRORS, ValueError) as err:
                print(f"Could not save a snapshot: {err}", file=sys.stderr)
                if args.every is None:
                    return 2  # one-off run: report the failure; a repeating run tries again next time
            if args.every is None:
                return 0
            time.sleep(args.every * 60)
    except KeyboardInterrupt:  # record() writes each line whole, so stopping mid-request loses nothing saved
        print("Stopped logging.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
