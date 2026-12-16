"""Picks the fight for the home page poster ("The next big attraction").

Only boxing and UFC fights can take the poster. Each one gets a score from two things:

  Belts : how many major belts are on the line (WBA, WBC, IBF, WBO). A UFC title counts
          like three belts, since it is the only one in its division.
          Undisputed and unification fights rank highest; interim titles a little lower.
  Stage : pay-per-view, a Netflix event, a stadium, a numbered UFC event,
          Riyadh Season, or a headline spot on DAZN / Paramount+ / ESPN / Prime.

The poster shows the highest score in the next 14 days (stars count: +3 for a main-event
fighter in agent/fighters.json). Only if nothing is on in that time does it look further ahead.

To override the robots, put a fight id in agent/poster_pin.json, e.g. {"id": "fj"}.
The pin holds until that fight is over, then the robots take back over.
"""
import datetime as dt
import json
import pathlib
import re

SPORTS = {"boxing", "ufc"}
BIG = 5
WINDOW = 14     # the poster only looks this many days ahead, unless nothing is on in that time
PIN = pathlib.Path(__file__).with_name("poster_pin.json")
BODIES = re.compile(r"\b(WBA|WBC|IBF|WBO)\b")
TITLE = re.compile(r"\b(title|championship|belt)\b", re.I)


def main_bout(f):
    b = next((s["b"][0] for s in f.get("card") or [] if isinstance(s, dict) and s.get("b")), None)
    if b and b[0] and b[2]:
        return b[0], b[2]
    m = re.search(r"([^:]+?)\s+vs\.?\s+([^:]+)$", f.get("f", ""), re.I)
    return (m.group(1).strip(), m.group(2).strip()) if m else (None, None)


def text_of(f):
    main = next((s["b"][0] for s in f.get("card") or [] if isinstance(s, dict) and s.get("b")), None)
    return " ".join(str(x or "") for x in (f.get("t"), f.get("f"), main[4] if main and len(main) > 4 else ""))


def belts(f):
    t = text_of(f)
    n = len(set(BODIES.findall(t)))
    if f.get("c") == "ufc":
        # A UFC title is the only belt in its division, so it counts like a three-belt boxing fight.
        # The BMF belt is a one-off, so it counts like a single belt.
        if re.search(r"\bBMF\b", t):
            n = 1
        elif TITLE.search(t):
            n = 3
    elif not n and TITLE.search(t):
        n = 1
    if not n:
        return 0
    score = 3 + 2 * (n - 1)                                  # 1 belt 3, 2 belts 5, 3 belts 7, 4 belts 9
    if re.search(r"\bundisputed\b", t, re.I):
        score = max(score, 9) + 2
    elif re.search(r"\bunification\b", t, re.I) and n < 2:
        score += 2
    if re.search(r"\binterim\b", t, re.I):
        score -= 1
    return score


def stage(f):
    tv = f"{f.get('w', '')} {f.get('wp', '')}".lower()
    s = 0
    s += 4 if "ppv" in tv or "pay-per-view" in tv else 0
    s += 3 if "netflix" in tv else 0
    s += 1 if re.search(r"dazn|paramount|espn|prime|tnt|peacock", tv) else 0
    s += 3 if re.search(r"\bstadium\b|\bstadio\b|\bestadio\b", f.get("v", ""), re.I) else 0
    s += 3 if re.search(r"\bUFC \d+\b", f.get("f", "")) else 0
    s += 2 if re.search(r"riyadh season", text_of(f), re.I) else 0
    return s


STARS = None


def stars(f):
    """+3 when a main-event fighter is one of the sport's stars (agent/fighters.json)."""
    global STARS
    if STARS is None:
        try:
            STARS = {n.lower() for n in json.loads(pathlib.Path(__file__).with_name("fighters.json").read_text())}
        except Exception:
            STARS = set()
    a, b = main_bout(f)
    return 3 if any(n and n.strip().lower() in STARS for n in (a, b)) else 0


def score(f):
    return belts(f) + stage(f) + stars(f)


def build(fights, out):
    today = dt.date.today()
    end = (today + dt.timedelta(days=92)).isoformat()
    ranked = sorted(({"id": f["id"], "s": score(f)} for f in fights
                     if f.get("id") and f.get("c") in SPORTS and today.isoformat() <= f.get("d", "") <= end),
                    key=lambda r: -r["s"])
    try:
        pin = json.loads(PIN.read_text()).get("id")
    except Exception:
        pin = None
    out.write_text(json.dumps({"pin": pin, "big": BIG, "window": WINDOW, "ranks": ranked}, separators=(",", ":")))
    return {r["id"]: r["s"] for r in ranked}, pin


def pick(fights, scores, pin=None, now=None):
    """Same rule as the home page."""
    now = now or dt.datetime.now(dt.timezone.utc)

    def start(f):
        return dt.datetime.fromisoformat(f["utc"].replace("Z", "+00:00")) if f.get("utc") else \
            dt.datetime.fromisoformat(f["d"] + "T23:59:59+00:00")

    pinned = next((f for f in fights if f.get("id") == pin and start(f) > now - dt.timedelta(hours=6)), None)
    if pinned:
        return pinned
    alive = [f for f in fights if f.get("id") in scores and start(f) > now - dt.timedelta(hours=6)]
    if not alive:
        return None
    soon = [f for f in alive if start(f) <= now + dt.timedelta(days=WINDOW)]
    pool = soon or alive
    return max(pool, key=lambda f: (scores[f["id"]], -start(f).timestamp()))
