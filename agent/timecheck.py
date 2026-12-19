"""Pre-fight time check: no guessed start times on fight day.

For every fight in the next 72 hours that has no start time yet, or whose time is only an
estimate (labelled "approx", "estimate" or "reported", or entered without a source), the robot looks
up the published schedule (broadcaster, promoter, reputable boxing/MMA sites) and:

  - two different sites agree (within 20 minutes)  -> the time is corrected and marked confirmed
  - a guessed time (entered without a source) still not confirmed 48 hours out
                                                    -> hidden ("Time TBA"), the guess kept in "utc_est"
  - the lookup itself fails                         -> nothing changes; it tries again next run

Each cited page is opened and has to actually contain the time it is quoted for, so
a time the model made up never goes live. Runs with the schedule robot.
"""
import datetime as dt
import json
import pathlib
import re
import sys

import requests

from common import AGENT, claude, domain, fetch_page, load_json, norm, save_json, FAST_MODEL

SITE = AGENT.parent / "site" / "data" / "fights.json"
REVIEW = AGENT / "fights_review.json"
NOW = dt.datetime.now(dt.timezone.utc)
SOON = dt.timedelta(hours=72)
HIDE = dt.timedelta(hours=48)
RECHECK = dt.timedelta(hours=6)
GUESS = re.compile(r"approx|estimat|reported|expected", re.I)
NEVER = {"boxrec.com", "tapology.com"}           # their terms don't allow robots

ASK = """You check fight start times. Use web search to find the published schedule for the fight below:
the broadcaster's or promoter's own page first, then major outlets (ESPN, Sky Sports, DAZN, The Ring,
BoxingScene, MMA Fighting, Yahoo Sports, Forbes...). Never use boxrec.com or tapology.com.
Answer with JSON only:
{"times": [{"url": "...", "kind": "ringwalks" | "main card" | "card start", "utc": "YYYY-MM-DDTHH:MM:00Z",
            "quote": "the exact words on that page that give the time, copied character for character"}]}
Only list a time a page actually states. Convert it to UTC carefully (ET = UTC-5 in winter, UK = UTC+0).
If you find nothing, answer {"times": []}."""


def when(text):
    try:
        return dt.datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None


def start_of(f):
    return when(f.get("utc") or f.get("utc_est") or "") or when((f.get("d") or "") + "T20:00:00+00:00")


def needs_check(f):
    if f.get("c") not in {"boxing", "ufc", "pfl", "bkfc", "one", "misfits", "rizin", "k1"}:
        return False
    st = start_of(f)
    if not st or not (NOW - dt.timedelta(hours=2) < st <= NOW + SOON):
        return False
    missing = not f.get("utc")             # no time at all yet: look it up too (Haney vs Paro had none on fight day)
    if not (missing or f.get("noest") or GUESS.search(f.get("lab") or "") or GUESS.search(f.get("cn") or "")):
        return False
    last = when(f.get("tchk") or "")
    every = dt.timedelta(hours=1) if st - NOW <= dt.timedelta(hours=24) else RECHECK   # hourly on fight day
    return not last or NOW - last >= every


def is_guess(f):
    """Entered without any source (as Bivol vs Smith was), as opposed to a time a site gave as approximate."""
    return bool(f.get("noest") or "estimate" in (f.get("cn") or "").lower())


def look_up(f):
    c = claude()
    if not c:
        return None
    who = f"{f['f']}, {f.get('d')} at {f.get('v') or 'venue TBA'}"
    try:
        msg = c.messages.create(model=FAST_MODEL, max_tokens=3000, system=ASK,
                                tools=[{"type": "web_search_20250305", "name": "web_search", "max_uses": 4}],
                                messages=[{"role": "user", "content": who}])
    except Exception as e:                       # never stop the schedule robot
        print(f"- {f['f']}: lookup failed ({e.__class__.__name__})")
        return None
    raw = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
    try:
        data = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
    except ValueError:
        return []
    return data.get("times") or []


def confirmed(f, times):
    """A time at least two different sites give, each checked on its own page."""
    ok = []
    for t in times:
        url, quote, utc = t.get("url") or "", t.get("quote") or "", when(t.get("utc") or "")
        site = domain(url)
        if not url or not utc or not quote or site in NEVER or any(site.endswith("." + n) for n in NEVER):
            continue
        page = norm(fetch_page(url, print))
        if len(norm(quote)) < 4 or norm(quote) not in page:
            print(f"- {site}: quote not found on the page, ignored.")
            continue
        ok.append((utc, (t.get("kind") or "main card").lower(), site))
    best = None
    for utc, kind, site in ok:
        agree = {s for u, k, s in ok if k == kind and abs((u - utc).total_seconds()) <= 1200}
        if len(agree) >= 2 and (not best or kind == "ringwalks" and best[1] != "ringwalks"):
            best = (utc, kind, sorted(agree))
    return best


def apply(path, fid, fn):
    data = load_json(path, None)
    if data is None:
        return
    for f in data:
        if f.get("id") == fid:
            fn(f)
    save_json(path, data)


def main():
    fights = load_json(SITE, [])
    todo = [f for f in fights if needs_check(f)]
    if not todo:
        print("Time check: nothing to confirm.")
        return
    for f in todo:
        stamp = NOW.isoformat().replace("+00:00", "Z")
        times = look_up(f)
        if times is None:
            continue                              # lookup didn't work: change nothing, try next run
        best = confirmed(f, times)
        if best:
            utc, kind, sites = best
            lab = {"ringwalks": "Ringwalks, approx.", "main card": "Main card", "card start": "Card start"}[kind]
            iso = utc.isoformat().replace("+00:00", "Z")

            def fix(x, iso=iso, lab=lab, sites=sites, stamp=stamp):
                x.update(utc=iso, lab=lab, tchk=stamp, tsrc=sites)
                x.pop("noest", None)
                x.pop("utc_est", None)
                if "estimate" in (x.get("cn") or "").lower():
                    x.pop("cn", None)
            for p in (SITE, REVIEW):
                apply(p, f["id"], fix)
            print(f"CONFIRMED: {f['f']} {kind} {iso} ({', '.join(sites)})")
        elif f.get("utc") and is_guess(f) and start_of(f) - NOW <= HIDE:
            def hide(x, stamp=stamp):
                x["utc_est"] = x.pop("utc", None)
                x["lab"] = "Time TBA"
                x["tchk"] = stamp
            for p in (SITE, REVIEW):
                apply(p, f["id"], hide)
            print(f"HIDDEN: {f['f']}: estimated time not confirmed by two sites, showing Time TBA.")
        else:
            for p in (SITE, REVIEW):
                apply(p, f["id"], lambda x, stamp=stamp: x.update(tchk=stamp))
            print(f"- {f['f']}: not confirmed yet; will check again.")


if __name__ == "__main__":
    main()
