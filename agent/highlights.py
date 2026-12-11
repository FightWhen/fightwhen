"""Official fight highlights: the Highlights section, and result stories.

Builds site/data/highlights.json: every fight from the last 30 days that has an
official highlight video, newest first. Also puts the video on that fight's result
story.

After a fight, its result story gets the official highlight video as soon as the
promoter or broadcaster posts it. Many post within an hour or two of the fight; we
check on every robot run (every 15 minutes) and keep looking for 2 days, since some (Netflix fights)
come late.

Only official channels count (HIGHLIGHT_CHANNELS in channels.json: promoters,
broadcasters, leagues). The video stays on YouTube: the story shows its thumbnail
and links to it, so the views and ad money go to the official channel. Nothing is
downloaded or re-uploaded. Costs no AI credit, only a little YouTube quota.
"""
import datetime as dt
import json
import os
import pathlib
import re
import sys
import unicodedata

import requests

AGENT = pathlib.Path(__file__).parent
STORIES = AGENT.parent / "site" / "data" / "stories.json"
FIGHTS = AGENT.parent / "site" / "data" / "fights.json"
STATE = AGENT / "state.json"
OUT = AGENT.parent / "site" / "data" / "highlights.json"
KEEP_DAYS = 30
FULL_SCAN = dt.timedelta(hours=3)        # look back through the whole month this often; recent fights every run
CONFIG = json.loads((AGENT / "channels.json").read_text())
KEY = os.environ.get("YOUTUBE_API_KEY", "")
NOW = dt.datetime.now(dt.timezone.utc)
LOOK_FOR = dt.timedelta(hours=48)
WORDS = re.compile(r"\b(highlights?|knock ?out|ko|tko|stoppage|full fight|fight recap|best moments)\b", re.I)
NOT_IT = re.compile(r"\b(preview|press conference|presser|face ?off|weigh[- ]?in|predict|reacts?|reaction|breakdown|podcast|interview|live stream|watch along)\b", re.I)


def load(path, default):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, ValueError):
        return default


def plain(text):
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]+", " ", text)


def surname(name):
    parts = plain(name).split()
    return parts[-1] if parts else ""


def when(text):
    try:
        return dt.datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None


def channel_ids():
    """Official channels' ids, from the ids the news robot already looked up."""
    known = load(STATE, {}).get("channel_ids", {})
    out = []
    for name in CONFIG.get("highlight_channels", []):
        ch = next((c for c in CONFIG["channels"] if c["name"] == name), {"name": name})
        cid = known.get(ch.get("handle") or ch["name"])
        if cid:
            out.append((name, cid))
    return out


def uploads(cid, pages=1):
    items, token = [], None
    for _ in range(pages):
        params = {"part": "snippet,contentDetails", "playlistId": "UU" + cid[2:], "maxResults": 50, "key": KEY}
        if token:
            params["pageToken"] = token
        r = requests.get("https://www.googleapis.com/youtube/v3/playlistItems", params=params, timeout=30)
        r.raise_for_status()
        data = r.json()
        items += data.get("items", [])
        token = data.get("nextPageToken")
        if not token:
            break
    return items


def main_pair(f):
    b = next((s["b"][0] for s in f.get("card") or [] if isinstance(s, dict) and s.get("b")), None)
    if b and b[0] and b[2]:
        return b[0], b[2], (b[5].get("res") if len(b) > 5 and isinstance(b[5], dict) else None)
    m = re.search(r"([^:]+?)\s+vs\.?\s+([^:]+)$", f.get("f", ""), re.I)
    return (m.group(1).strip(), m.group(2).strip(), None) if m else (None, None, None)


def best_video(videos, a, b, start):
    best = None
    for v in videos:
        t = plain(v["title"])
        if not v["published"] or v["published"] < start or not a or not b:
            continue
        if not (re.search(rf"\b{re.escape(a)}\b", t) and re.search(rf"\b{re.escape(b)}\b", t)):
            continue
        if not WORDS.search(v["title"]) or NOT_IT.search(v["title"]):
            continue
        score = (2 if re.search(r"highlight", t) else 1, -v["published"].timestamp())
        if not best or score > best[0]:
            best = (score, v)
    return best[1] if best else None


def search_official(query, official, a, b, start):
    try:
        r = requests.get("https://www.googleapis.com/youtube/v3/search",
                         params={"part": "snippet", "q": query, "type": "video", "maxResults": 15,
                                 "publishedAfter": start.isoformat().replace("+00:00", "Z"), "key": KEY}, timeout=30)
        r.raise_for_status()
    except requests.RequestException as e:
        print(f"- search failed: {e.__class__.__name__}")
        return None
    videos = [{"id": it["id"]["videoId"], "title": it["snippet"]["title"],
               "channel": official[it["snippet"]["channelId"]],
               "published": when(it["snippet"]["publishedAt"])}
              for it in r.json().get("items", []) if it["snippet"].get("channelId") in official]
    return best_video(videos, a, b, start)


def main():
    if not KEY:
        sys.exit("Set YOUTUBE_API_KEY.")
    stories = load(STORIES, [])
    fight_list = load(FIGHTS, [])
    fights = {f["id"]: f for f in fight_list}
    out = load(OUT, {"items": []})
    found = {x["fid"]: x for x in out.get("items", [])}
    last_full = when(out.get("full", "")) if out.get("full") else None
    full = not last_full or NOW - last_full >= FULL_SCAN

    # Fights to look for: the last 30 days on a full scan, otherwise the last 2 days.
    window = dt.timedelta(days=KEEP_DAYS) if full else LOOK_FOR
    wanted = []
    for f in fight_list:
        start = when(f.get("utc") or "") or when((f.get("d") or "") + "T23:00:00+00:00")
        if not start or not (dt.timedelta(hours=1) <= NOW - start <= window) or f["id"] in found:
            continue
        a, b, res = main_pair(f)
        if a and b:
            wanted.append((f, start, a, b, res))
    story_wait = [s for s in stories if s.get("kind") == "result" and not s.get("clip") and s.get("fid")]

    added = 0
    if wanted:
        videos = []
        for name, cid in channel_ids():
            try:
                for it in uploads(cid, pages=4 if full else 1):
                    published = when(it["contentDetails"].get("videoPublishedAt") or it["snippet"]["publishedAt"])
                    videos.append({"id": it["contentDetails"]["videoId"], "title": it["snippet"]["title"],
                                   "channel": name, "published": published})
            except requests.RequestException as e:
                print(f"- {name}: {e.__class__.__name__}")
        official = {cid: name for name, cid in channel_ids()}
        tried = set(out.get("searched", []))
        for f, start, a, b, res in wanted:
            v = best_video(videos, surname(a), surname(b), start)
            if not v and f["id"] not in tried and len(tried) < 400:
                # Not in the channels' recent uploads: one YouTube search per fight, ever (searches cost more quota).
                tried.add(f["id"])
                v = search_official(f"{a} vs {b} highlights", official, surname(a), surname(b), start)
            if not v:
                continue
            found[f["id"]] = {"fid": f["id"], "a": a, "b": b, "c": f.get("c", ""), "d": f.get("d", ""),
                              "res": res, "vid": v["id"], "title": v["title"], "channel": v["channel"],
                              "posted": v["published"].isoformat().replace("+00:00", "Z")}
            added += 1
            print(f"HIGHLIGHTS: {a} vs {b} <- {v['channel']}: {v['title']}")
    else:
        print("No fights waiting for highlights.")

    # Result stories get the video too.
    tagged = 0
    for s in story_wait:
        x = found.get(s["fid"])
        if x:
            s["clip"] = f"https://www.youtube.com/watch?v={x['vid']}"
            s["clipsrc"] = x["channel"]
            tagged += 1
    if tagged:
        STORIES.write_text(json.dumps(stories, ensure_ascii=False, indent=1) + "\n")

    cutoff = (NOW - dt.timedelta(days=KEEP_DAYS)).date().isoformat()
    items = sorted((x for x in found.values() if x.get("d", "") >= cutoff), key=lambda x: (x["d"], x["posted"]), reverse=True)
    new = {"updated": out.get("updated", ""), "full": (NOW.isoformat().replace("+00:00", "Z") if full else out.get("full", "")),
           "items": items, "searched": sorted(tried) if wanted else out.get("searched", [])}
    if added or items != out.get("items") or full or new["searched"] != out.get("searched", []):
        new["updated"] = NOW.isoformat().replace("+00:00", "Z") if (added or items != out.get("items")) else new["updated"]
        OUT.write_text(json.dumps(new, ensure_ascii=False, indent=1) + "\n")
    print(f"{len(items)} fights with highlights in the last {KEEP_DAYS} days ({added} new). Result stories updated: {tagged}.")


if __name__ == "__main__":
    main()
