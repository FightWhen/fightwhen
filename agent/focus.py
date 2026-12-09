"""Keeps the news on the main stories.

A news item is worth writing up only if it is about:
  - a fighter in the main event (or co-main) of a fight in the next 30 days,
  - a big name (agent/fighters.json: champions and the sport's stars), or
  - a result (always kept, and never counted against the cap).

At most DAILY_CAP written stories go live per day (Chicago time). Results, fight-week
previews and weekend roundups are built from our own schedule, so they don't count.
When there are more candidates than room, the ones about the soonest big fights go first.

Change the numbers in agent/channels.json: "news_per_day" and "news_fight_window_days".
"""
import datetime as dt
import json
import pathlib
import re
from zoneinfo import ZoneInfo

AGENT = pathlib.Path(__file__).parent
CONFIG = json.loads((AGENT / "channels.json").read_text())
DAILY_CAP = int(CONFIG.get("news_per_day", 12))
WINDOW_DAYS = int(CONFIG.get("news_fight_window_days", 30))
FREE_KINDS = {"result", "preview", "roundup"}
CHICAGO = ZoneInfo("America/Chicago")
TOO_COMMON = set(CONFIG.get("too_common_names", [])) | {"garcia", "lopez", "davis", "smith", "johnson", "brown",
                                                          "jones", "williams", "rodriguez", "martinez", "silva"}


def _main_bouts(f):
    rows = [s["b"] for s in f.get("card") or [] if isinstance(s, dict) and s.get("b")]
    bouts = [b for row in rows for b in row][:2]          # main event and co-main
    if not bouts:
        part = max(f.get("f", "").split(":"), key=lambda p: " vs" in p.lower())
        pair = re.split(r"\s+vs\.?\s+", part.strip())
        if len(pair) == 2:
            bouts = [[pair[0], None, pair[1]]]
    return bouts


def main_names(fights, today=None):
    """Full names of the fighters a story has to be about. Returns {full name: days until their fight}."""
    today = today or dt.datetime.now(CHICAGO).date()
    names = {}
    for f in fights:
        try:
            days = (dt.date.fromisoformat(f["d"]) - today).days
        except (KeyError, ValueError):
            continue
        if not -3 <= days <= WINDOW_DAYS:            # the last 3 days too, so results get written up
            continue
        for b in _main_bouts(f):
            for n in (b[0], b[2]):
                if n and str(n).strip().lower() not in ("tba", "tbd"):
                    names[str(n).strip()] = min(max(days, 0), names.get(str(n).strip(), 999))
    for n in json.loads((AGENT / "fighters.json").read_text()):
        names.setdefault(n, 60)                             # big names with no fight soon rank after fight week
    return names


def words_for(names):
    """Lowercase words to look for: each full name, plus the surname when it is distinctive."""
    out = {}
    for n, days in names.items():
        low = n.lower()
        out[low] = min(days, out.get(low, 999))
        last = low.split()[-1]
        if len(last) >= 5 and last not in TOO_COMMON:
            out[last] = min(days, out.get(last, 999))
    return out


def match(text, words):
    """Days until the soonest fight this text is about, or None if it isn't about a main story."""
    t = text.lower()
    hits = [d for w, d in words.items() if re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", t)]
    return min(hits) if hits else None


def today_count(stories):
    today = dt.datetime.now(CHICAGO).date()
    n = 0
    for s in stories:
        if s.get("kind") in FREE_KINDS or (s.get("mood") or "").lower() == "result":
            continue
        try:
            when = dt.datetime.fromisoformat(s.get("published", "").replace("Z", "+00:00")).astimezone(CHICAGO).date()
        except ValueError:
            continue
        n += when == today
    return n


def room(stories):
    """How many more written stories can go live today."""
    return max(0, DAILY_CAP - today_count(stories))
