"""Keeps the news feed moving between interviews.

Four kinds of short story, all published straight to the site:

- Results: a story for every main event and title fight once the results robot
  has posted the winner (checked against two sources there). No model needed.
- Fight week previews: one per main event in the next 7 days, from our own card data.
- Weekend roundup: from Thursday, one story listing the weekend's cards.
- News briefs: short, credited summaries of items from combat sports news feeds,
  written by the fast model from the feed item alone, with every name checked
  against the item. Capped per run and per day to keep costs small.

Take any story down by removing it from site/data/stories.json (or with the
"Remove a story" workflow): a removed story is never written again.
"""
import datetime as dt
import hashlib
import re

from common import (AGENT, NOW, SITE_DATA, TODAY, ask_json, load_json, main_event, norm, save_json,
                    slug, surname)
import focus
import wire

STORIES_PATH = SITE_DATA / "stories.json"
FIGHTS_PATH = SITE_DATA / "fights.json"
CACHE_PATH = AGENT / "briefs_cache.json"

RESULT_DAYS = 3            # write result stories for cards in the last 3 days
PREVIEW_DAYS = 7           # fight week
BRIEF_MAX_AGE_H = 24       # only fresh news items
BRIEF_ASKS_PER_RUN = 6     # model calls per run
BRIEFS_PER_DAY = 10        # most briefs published in one day
BRIEF_EVERY_HOURS = 2      # read the feeds at most this often

SPORT = {"boxing": "Boxing", "ufc": "UFC", "pfl": "PFL", "one": "ONE", "bkfc": "BKFC",
         "misfits": "Misfits", "k1": "K-1", "rizin": "Rizin"}

BRIEF = """You turn one combat sports news item into a short news brief for a fight schedule site.
Use ONLY facts stated in the item. Never add records, dates, odds, history or anything you know
from elsewhere. No quotes. Write in plain, neutral words, in your own words (do not copy sentences).

Reply with JSON only:
{"keep": true or false,
 "why": "one line",
 "h": "headline in Title Case, max 70 characters",
 "sum": "one sentence, max 160 characters",
 "body": ["2 or 3 short paragraphs, each 1 to 3 sentences"],
 "tags": ["the fighters, promoters or events named in the item, as spelled there"],
 "c": "boxing" | "ufc" | "pfl" | "one" | "bkfc" | "misfits" | "k1" | "rizin",
 "mood": "Callout" | "Card change" | "Injury" | "Hype" | "Bad blood" | "Respect" | "Result"}

keep = true only for real news about fighters or fights: a fight booked or changed, a result, an
injury, a signing, a callout, a ruling, a title change. keep = false for opinion columns, rankings,
betting picks, "what's next" speculation, round-ups, podcasts and anything you cannot write from
the item alone. The first paragraph must say who reported it, e.g. "BoxingScene reports that..."."""


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def short(name):
    """Surname for headlines, keeping two-word surnames like De La Hoya whole enough."""
    parts = (name or "").split()
    return parts[-1] if parts else name


def bout_rows(fight):
    for si, sec in enumerate(fight.get("card", [])):
        for bi, b in enumerate(sec.get("b", [])):
            yield si, bi, b


def label(b):
    return b[4] if len(b) > 4 and isinstance(b[4], str) else ""


def is_big(si, bi, b):
    return (si == 0 and bi == 0) or "title" in label(b).lower()


def nice_day(d):
    day = dt.date.fromisoformat(d)
    return f"{day:%A}, {day:%B} {day.day}"


def story(fid, sid, c, mood, h, sm, body, tags, ev, kind, src="FightWhen", url=""):
    return {"fid": fid, "c": c if c in SPORT else "boxing", "mood": mood, "h": h, "sum": sm,
            "tags": tags[:6], "q": "", "who": "", "ctx": "", "ev": (ev or "").upper()[:28],
            "body": body[:6], "id": sid, "src": src, "url": url, "clip": "", "kind": kind,
            "published": iso(NOW)}


# ---------- results ----------

def result_stories(fights):
    out = []
    since = (TODAY - dt.timedelta(days=RESULT_DAYS)).isoformat()
    for f in fights:
        if not (since <= f["d"] <= TODAY.isoformat()):
            continue
        for si, bi, b in bout_rows(f):
            res = b[5].get("res") if len(b) > 5 and isinstance(b[5], dict) else None
            if not res or not is_big(si, bi, b) or not b[0] or not b[2]:
                continue
            a, z = b[0], b[2]
            m = res.get("m") or "decision"
            rnd = f" in round {res['r']}" if res.get("r") else ""
            if res.get("w") in ("a", "b"):
                win, lose = (a, z) if res["w"] == "a" else (z, a)
                ko = re.search(r"\b(t?ko|knockout|stoppage|rtd|submission)\b", m, re.I)
                verb = "Stops" if ko else ("Edges" if "split" in m.lower() or "majority" in m.lower() else "Beats")
                h = f"{short(win)} {verb} {short(lose)}" + (f" in Round {res['r']}" if ko and res.get("r") else "")
                sm = f"{win} beat {lose} by {m}{rnd}."
                first = f"{win} beat {lose} by {m}{rnd} on {nice_day(f['d'])}" + (f" at {f['v']}." if f.get("v") and f["v"] != "TBA" else ".")
            elif res.get("w") == "d":
                h, sm = f"{short(a)} and {short(z)} Fight to a Draw", f"{a} and {z} fought to a {m}."
                first = f"{a} and {z} fought to a {m} on {nice_day(f['d'])}."
            else:
                h, sm = f"{short(a)} vs {short(z)}: {m.title()}", f"{a} vs {z} ended in a {m}{rnd}."
                first = f"{a} vs {z} ended in a {m}{rnd} on {nice_day(f['d'])}."
            body = [first]
            if label(b):
                body.append(f"The bout: {label(b).replace(' · ', ', ')}"
                            + (f", on the {f['f']} card." if not (si == 0 and bi == 0) else "."))
            if f.get("cn") and si == 0 and bi == 0:
                body.append(f["cn"])
            out.append(story(f["id"], f"result-{f['id']}-{slug(a)}-{slug(z)}", f.get("c"), "Result",
                             h, sm, body, [a, z], f.get("f", ""), "result"))
    return out


# ---------- previews and roundup ----------

def card_lines(f, skip_first=True, n=4):
    lines = []
    for si, bi, b in bout_rows(f):
        if skip_first and si == 0 and bi == 0:
            continue
        if b[0] and b[2] and norm(b[0]) not in ("tba", "tbd") and norm(b[2]) not in ("tba", "tbd"):
            lines.append(f"{b[0]} vs {b[2]}" + (f" ({label(b).split(' · ')[0]})" if label(b) else ""))
        if len(lines) >= n:
            break
    return lines


def preview_stories(fights):
    out = []
    end = (TODAY + dt.timedelta(days=PREVIEW_DAYS)).isoformat()
    for f in fights:
        if not (TODAY.isoformat() < f["d"] <= end):
            continue
        a, z = main_event(f)
        if not a or not z or "tba" in norm(a + z):
            continue
        rows = list(bout_rows(f))
        b = rows[0][2] if rows else [a, "", z, "", ""]
        ra, rz = (b[1] if len(b) > 1 else ""), (b[3] if len(b) > 3 else "")
        both = all(r and re.match(r"^\d+-\d+", r) for r in (ra, rz))
        rec = lambda r: f" ({r})" if both else ""
        body = [f"{a}{rec(b[1] if len(b) > 1 else '')} and {z}{rec(b[3] if len(b) > 3 else '')} meet on "
                f"{nice_day(f['d'])}" + (f" at {f['v']}." if f.get("v") and f["v"] != "TBA" else ".")]
        if label(b):
            body.append(f"The bout: {label(b).replace(' · ', ', ')}.")
        if f.get("w") and f["w"] != "TBA":
            body.append(f"Watch on {f['w']}. Open the fight card below for the start time where you are.")
        else:
            body.append("Open the fight card below for the start time where you are.")
        more = card_lines(f)
        if more:
            body.append("Also on the card: " + "; ".join(more) + ".")
        out.append(story(f["id"], f"preview-{f['id']}", f.get("c"), "Calm before the storm",
                         f"Fight Week: {short(a)} vs {short(z)}",
                         f"{a} and {z} headline {nice_day(f['d'])}. Times, card and where to watch.",
                         body, [a, z], f.get("f", ""), "preview"))
    return out


def roundup_story(fights):
    if TODAY.weekday() not in (3, 4, 5):          # Thursday to Saturday
        return []
    fri = TODAY + dt.timedelta(days=4 - TODAY.weekday())
    days = [(fri + dt.timedelta(days=i)).isoformat() for i in range(3)]
    cards = sorted((f for f in fights if f["d"] in days), key=lambda f: (f["d"], f.get("utc", "")))
    if len(cards) < 2:
        return []
    body, tags = [], []
    for f in cards[:10]:
        a, z = main_event(f)
        where = f" on {f['w']}" if f.get("w") and f["w"] != "TBA" else ""
        body_line = f"{dt.date.fromisoformat(f['d']):%A}: {f['f']} ({SPORT.get(f.get('c'), 'Boxing')}{where})."
        body.append(body_line)
        if a:
            tags.append(a)
    body = ["Every card this weekend, in order. Open any fight for start times in your time zone."] + body[:5]
    if len(cards) > 5:
        body[-1] += f" Plus {len(cards) - 5} more on the schedule."
    def weight(f):
        top = next((b for _, _, b in bout_rows(f)), [])
        return ("title" in label(top).lower()) * 2 + ("ppv" in (f.get("w") or "").lower()) * 2 + (f.get("c") == "ufc")
    heads = [f"{short(main_event(f)[0])}-{short(main_event(f)[1])}"
             for f in sorted(cards, key=weight, reverse=True)[:3] if main_event(f)[0]]
    return [story(None, f"weekend-{days[0]}", cards[0].get("c"), "Hype",
                  f"This Weekend's Fights: {', '.join(heads)}"[:80],
                  f"{len(cards)} cards from {dt.date.fromisoformat(days[0]):%A} to Sunday, with times and where to watch.",
                  body, tags, "THIS WEEKEND", "roundup")]


# ---------- news briefs ----------

def names_ok(brief, item_text):
    """Every capitalised name in the brief must appear in the feed item."""
    src = norm(item_text)
    text = " ".join([brief.get("h", ""), brief.get("sum", "")] + list(brief.get("body", [])))
    for word in set(re.findall(r"\b[A-Z][a-z]{3,}\b", text)):
        if word.lower() in ("boxing", "fight", "title", "champion", "heavyweight", "lightweight", "welterweight",
                            "middleweight", "featherweight", "bantamweight", "flyweight", "cruiserweight",
                            "reports", "according", "world", "belt", "card", "bout", "event", "round", "after",
                            "with", "will", "says", "said", "than", "that", "this", "their", "they", "from",
                            "news", "fighting", "championship", "interim", "undisputed", "super", "light"):
            continue
        if word.lower() not in src:
            return False
    return True


def outlet(url):
    d = wire.domain(url)
    return {"boxingscene.com": "BoxingScene", "ringmagazine.com": "The Ring", "badlefthook.com": "Bad Left Hook",
            "boxingnews24.com": "BoxingNews24", "boxingnewsonline.net": "Boxing News",
            "mmafighting.com": "MMA Fighting", "bloodyelbow.com": "Bloody Elbow",
            "mmajunkie.usatoday.com": "MMA Junkie", "sherdog.com": "Sherdog",
            "fightmag.com": "Fight Magazine"}.get(d, d)


def watch_names(fights):
    names = set()
    horizon = (TODAY + dt.timedelta(days=60)).isoformat()
    for f in fights:
        if TODAY.isoformat() <= f["d"] <= horizon:
            for _, _, b in bout_rows(f):
                for n in (b[0], b[2]):
                    if n and len(surname(n)) >= 4:
                        names.add(surname(n))
    return names


def brief_stories(fights, existing, cache):
    last = cache.get("last_read")
    if last and NOW - dt.datetime.fromisoformat(last.replace("Z", "+00:00")) < dt.timedelta(hours=BRIEF_EVERY_HOURS):
        return []
    cache["last_read"] = iso(NOW)
    today_count = sum(1 for s in existing if s.get("kind") == "brief" and s.get("published", "")[:10] == TODAY.isoformat())
    room = min(BRIEFS_PER_DAY - today_count, focus.room(existing))   # also inside the site-wide daily cap
    if room <= 0:
        return []
    seen = set(cache.setdefault("seen", []))
    fwords = focus.words_for(focus.main_names(fights))
    recent_tags = {norm(t) for s in existing if s.get("published", "") >= iso(NOW - dt.timedelta(hours=36))
                   for t in s.get("tags", [])}
    items = []
    wcache = load_json(AGENT / "wire_cache.json", {})
    for site in wire.SITES:
        for feed in wire.find_feeds(site, wcache):
            try:
                items += wire.read_feed(feed)
            except Exception as e:
                print(f"- {feed}: {e.__class__.__name__}")
    fresh = []
    for it in items:
        if not it.get("link") or it["link"] in seen:
            continue
        if it.get("when") and NOW - it["when"] > dt.timedelta(hours=BRIEF_MAX_AGE_H):
            continue
        text = f"{it['title']} {it['summary']}"
        days = focus.match(text, fwords)          # main stories only (see focus.py)
        if days is None:
            continue
        fresh.append((days, it))
    fresh.sort(key=lambda x: x[0])                # soonest big fights first
    out, asked = [], 0
    for _, it in fresh:
        if asked >= BRIEF_ASKS_PER_RUN or len(out) >= room:
            break
        seen.add(it["link"])
        asked += 1
        src = outlet(it["link"])
        item_text = f"Outlet: {src}\nTitle: {it['title']}\nText: {it['summary']}"
        try:
            b = ask_json(BRIEF, item_text, max_tokens=1500)
        except Exception as e:
            print(f"- brief failed: {e.__class__.__name__}")
            continue
        if not b or not b.get("keep"):
            print(f"- passed: {it['title'][:80]} ({(b or {}).get('why', 'no answer')})")
            continue
        if not names_ok(b, item_text):
            print(f"- rejected (name not in item): {it['title'][:80]}")
            continue
        tags = [t for t in b.get("tags", []) if isinstance(t, str)][:6]
        if len({norm(t) for t in tags} & recent_tags) >= 2:
            print(f"- already covered: {it['title'][:80]}")
            continue
        recent_tags |= {norm(t) for t in tags}
        fid = None
        for f in fights:
            a, z = main_event(f)
            if a and z and f["d"] >= TODAY.isoformat() and {surname(a), surname(z)} <= {surname(t) for t in tags}:
                fid = f["id"]
                break
        s = story(fid, f"brief-{slug(b['h'])[:60]}-{hashlib.sha1(it['link'].encode()).hexdigest()[:6]}", b.get("c"),
                  b.get("mood") if b.get("mood") in ("Callout", "Card change", "Injury", "Hype", "Bad blood", "Respect", "Result") else "Hype",
                  str(b["h"])[:90], str(b.get("sum", ""))[:200], [str(x) for x in b.get("body", [])][:3],
                  tags, "", "brief", src=src, url=it["link"])
        out.append(s)
        print(f"- BRIEF: {s['h']} ({src})")
    cache["seen"] = list(seen)[-2000:]
    return out


def main():
    fights = load_json(FIGHTS_PATH, [])
    stories = load_json(STORIES_PATH, [])
    cache = load_json(CACHE_PATH, {})
    have = {s["id"] for s in stories}
    gone = set(cache.get("live", [])) - have          # taken down on purpose: never write again
    blocked = set(cache.get("blocked", [])) | gone
    cache["blocked"] = sorted(blocked)[-1000:]

    new = result_stories(fights) + preview_stories(fights) + roundup_story(fights)
    new = [s for s in new if s["id"] not in have and s["id"] not in blocked]
    try:
        new += [s for s in brief_stories(fights, stories, cache) if s["id"] not in have]
    except Exception as e:                            # the feeds never stop the rest
        print(f"Briefs skipped: {e.__class__.__name__}: {e}")
    for s in new:
        print(f"NEW {s['kind'].upper()}: {s['h']}")
    if new:
        log_path = AGENT / "published_now.json"
        save_json(log_path, load_json(log_path, []) + [{"id": s["id"], "h": s["h"], "src": s["src"]} for s in new])
    stories = new + stories
    cache["live"] = sorted({s["id"] for s in stories})
    save_json(STORIES_PATH, stories)
    save_json(CACHE_PATH, cache)
    print(f"{len(new)} new stories.")


if __name__ == "__main__":
    main()
