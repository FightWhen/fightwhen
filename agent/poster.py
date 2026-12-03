"""Scores upcoming fights so the home page poster shows the biggest one.

Score = fighter fame + stakes + card size.
  fame   : Wikipedia page views of both main-event fighters over the last 30 days (log scale),
           so boxing, UFC, PFL and bare knuckle are judged the same way.
  stakes : title fight, unification or undisputed, pay-per-view.
  card   : a numbered UFC/PFL/BKFC event, or a main event with a co-main.
The home page then shows the highest score in the next 7 days, or the highest
score coming up if nothing big is on that week.

Wikipedia is free and public (CC BY-SA). If it can't be reached, scores fall back to
stakes alone, so the site always builds.
"""
import datetime as dt
import json
import math
import re
import urllib.parse
import urllib.request

API = "https://en.wikipedia.org/w/api.php"
UA = "FightWhenBot/1.0 (https://fightwhen.com; fightwhen003@gmail.com)"
TITLE = re.compile(r"\b(WBA|WBC|IBF|WBO|IBO|title|championship|belt)\b", re.I)
UNIFY = re.compile(r"\b(unification|undisputed|unified)\b", re.I)
EVENT = re.compile(r"\b(UFC \d+|PFL (World )?Championship|BKFC \d+)\b", re.I)


def main_bout(f):
    b = next((s["b"][0] for s in f.get("card") or [] if isinstance(s, dict) and s.get("b")), None)
    if b and b[0] and b[2]:
        return b[0], b[2]
    m = re.search(r"([^:]+?)\s+vs\.?\s+([^:]+)$", f.get("f", ""), re.I)
    return (m.group(1).strip(), m.group(2).strip()) if m else (None, None)


def pageviews(names):
    """30-day Wikipedia views per name. Follows redirects, ignores disambiguation pages."""
    views = {}
    names = [n for n in dict.fromkeys(names) if n]
    for i in range(0, len(names), 40):
        chunk = names[i:i + 40]
        q = urllib.parse.urlencode({"action": "query", "format": "json", "formatversion": 2, "redirects": 1,
                                    "prop": "pageviews|pageprops", "pvipdays": 30, "ppprop": "disambiguation",
                                    "titles": "|".join(chunk)})
        req = urllib.request.Request(f"{API}?{q}", headers={"User-Agent": UA})
        data = json.load(urllib.request.urlopen(req, timeout=20))["query"]
        alias = {}
        for k in ("normalized", "redirects"):
            for r in data.get(k, []):
                alias[r["to"]] = alias.get(r["from"], r["from"])
        for p in data.get("pages", []):
            if p.get("missing") or "disambiguation" in (p.get("pageprops") or {}):
                continue
            total = sum(v or 0 for v in (p.get("pageviews") or {}).values())
            src = p["title"]
            while src in alias:
                src = alias[src]
            views[src] = total
    return views


def score(f, views):
    a, b = main_bout(f)
    fame = sum(math.log10((views.get(n) or 0) + 1) for n in (a, b))
    text = " ".join(str(f.get(k) or "") for k in ("t", "u", "f"))
    main = next((s["b"][0] for s in f.get("card") or [] if isinstance(s, dict) and s.get("b")), None)
    if main and len(main) > 4:
        text += " " + str(main[4])
    stakes = (2 if TITLE.search(text) else 0) + (1.5 if UNIFY.search(text) else 0)
    stakes += 1.5 if "ppv" in f"{f.get('w', '')} {f.get('wp', '')}".lower() else 0
    card = (1 if EVENT.search(f.get("f", "")) else 0) + (0.5 if f.get("u") else 0)
    return round(fame + stakes + card, 2)


def build(fights, out):
    today = dt.date.today()
    soon = [f for f in fights if f.get("id") and today.isoformat() <= f.get("d", "") <= (today + dt.timedelta(days=92)).isoformat()]
    names = [n for f in soon for n in main_bout(f)]
    try:
        views = pageviews(names)
    except Exception as err:          # never stop the site from building
        print(f"Poster: Wikipedia views unavailable ({err.__class__.__name__}); using stakes only.")
        views = {}
    ranked = sorted(({"id": f["id"], "s": score(f, views)} for f in soon), key=lambda r: -r["s"])
    out.write_text(json.dumps(ranked, separators=(",", ":")))
    return {r["id"]: r["s"] for r in ranked}


def pick(fights, scores, now=None):
    """Same rule as the home page: biggest in the next 7 days, else biggest coming up."""
    now = now or dt.datetime.now(dt.timezone.utc)

    def start(f):
        return dt.datetime.fromisoformat(f["utc"].replace("Z", "+00:00")) if f.get("utc") else \
            dt.datetime.fromisoformat(f["d"] + "T23:59:59+00:00")

    live = [f for f in fights if f.get("id") in scores and start(f) > now - dt.timedelta(hours=6)]
    if not live:
        return None
    week = [f for f in live if start(f) <= now + dt.timedelta(days=7)]
    pool = week if week and max(scores[f["id"]] for f in week) >= BIG else live
    return max(pool, key=lambda f: (scores[f["id"]], -start(f).timestamp()))


BIG = 10     # a week's best has to reach this, or the poster shows the biggest fight further out
