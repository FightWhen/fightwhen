import os, datetime as dt, sys
sys.path.insert(0, os.path.dirname(__file__))
import highlights as h
NOW = dt.datetime.now(dt.timezone.utc)
for name, cid in [("P+", "UCS-uZIRjDlmyYHw2jUyCxzQ"), ("EUR", "UCU8bQExxd38i-mnn-GLOtfA")]:
    for it in h.uploads(cid, pages=3):
        p = h.when(it["contentDetails"].get("videoPublishedAt") or it["snippet"]["publishedAt"])
        if NOW - p > dt.timedelta(days=30): break
        t = it["snippet"]["title"]
        if "#" not in t: print("T", name, p.date(), "|", t)
