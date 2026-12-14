import os, json, collections, datetime as dt, requests, sys
sys.path.insert(0, os.path.dirname(__file__))
import highlights as h
KEY = os.environ["YOUTUBE_API_KEY"]
NOW = dt.datetime.now(dt.timezone.utc)
cid = dict(h.channel_ids())["UFC"]
items = h.uploads(cid, pages=10)
print("UFC uploads fetched:", len(items))
for it in items:
    p = h.when(it["contentDetails"].get("videoPublishedAt") or it["snippet"]["publishedAt"])
    if NOW - p > dt.timedelta(days=30): break
    t = it["snippet"]["title"]
    print("T", p.date(), "MATCH" if h.fight_in_title(t) else "-", "|", t)
after = (NOW - dt.timedelta(days=21)).isoformat().replace("+00:00", "Z")
for q in ["UFC fight highlights", "UFC highlights knockout"]:
    r = requests.get("https://www.googleapis.com/youtube/v3/search", params={"part": "snippet", "q": q, "type": "video",
        "maxResults": 50, "publishedAfter": after, "order": "viewCount", "key": KEY}, timeout=30).json()
    c = collections.Counter((i["snippet"]["channelTitle"], i["snippet"]["channelId"]) for i in r.get("items", []))
    print("SEARCH", q, c.most_common(15))
