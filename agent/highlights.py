"""Adds official fight highlights to result stories.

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


def uploads(cid):
    r = requests.get("https://www.googleapis.com/youtube/v3/playlistItems",
                     params={"part": "snippet,contentDetails", "playlistId": "UU" + cid[2:],
                             "maxResults": 25, "key": KEY}, timeout=30)
    r.raise_for_status()
    return r.json().get("items", [])


def main():
    if not KEY:
        sys.exit("Set YOUTUBE_API_KEY.")
    stories = load(STORIES, [])
    fights = {f["id"]: f for f in load(FIGHTS, [])}
    waiting = []
    for s in stories:
        if s.get("kind") != "result" or s.get("clip") or not s.get("fid"):
            continue
        f = fights.get(s["fid"]) or {}
        start = when(f.get("utc") or "") or when((s.get("published") or "")) or NOW
        if dt.timedelta(0) <= NOW - start <= LOOK_FOR:
            names = [t for t in s.get("tags", []) if t][:2]
            if len(names) == 2:
                waiting.append((s, start, [surname(n) for n in names]))
    if not waiting:
        print("No recent results waiting for highlights.")
        return

    videos = []
    for name, cid in channel_ids():
        try:
            for it in uploads(cid):
                published = when(it["contentDetails"].get("videoPublishedAt") or it["snippet"]["publishedAt"])
                videos.append({"id": it["contentDetails"]["videoId"], "title": it["snippet"]["title"],
                               "channel": name, "published": published})
        except requests.RequestException as e:
            print(f"- {name}: {e.__class__.__name__}")

    added = 0
    for s, start, (a, b) in waiting:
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
        if best:
            v = best[1]
            s["clip"] = f"https://www.youtube.com/watch?v={v['id']}"
            s["clipsrc"] = v["channel"]
            added += 1
            print(f"HIGHLIGHTS: {s['h']} <- {v['channel']}: {v['title']}")
    if added:
        STORIES.write_text(json.dumps(stories, ensure_ascii=False, indent=1) + "\n")
    print(f"Added highlights to {added} of {len(waiting)} recent results.")


if __name__ == "__main__":
    main()
