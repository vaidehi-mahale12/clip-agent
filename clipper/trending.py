"""Trending videos for inspiration, via the YouTube Data API (chart=mostPopular).

Needs a plain API key: YOUTUBE_API_KEY (Google Cloud -> Credentials -> API key).
Each country request costs 1 quota unit; results are cached for 15 minutes.
"""
import datetime
import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter

API = "https://www.googleapis.com/youtube/v3/videos"
GLOBAL_REGIONS = ["US", "IN", "GB", "BR", "JP", "DE", "ID", "MX", "KR", "FR"]
REGIONS = {
    "India": "IN", "Global (combined)": "GLOBAL", "United States": "US", "United Kingdom": "GB",
    "Canada": "CA", "Australia": "AU", "Brazil": "BR", "Japan": "JP", "Germany": "DE", "Indonesia": "ID",
}
CATEGORIES = {
    "All": "0", "Entertainment": "24", "Education": "27", "Science & Tech": "28", "People & Blogs": "22",
    "Comedy": "23", "Gaming": "20", "Sports": "17", "News & Politics": "25", "Music": "10",
    "Film & Animation": "1", "How-to & Style": "26",
}
FLAGS = {c: "".join(chr(0x1F1E6 + ord(ch) - 65) for ch in c) for c in
         set(GLOBAL_REGIONS) | {v for v in REGIONS.values() if v != "GLOBAL"}}
STOP = set("""a an the and or but if of to in on at for from by with without into over under about after before
is are was were be been being it its this that these those you your yours we our us they them their he she his her
i me my mine not no yes vs so too very just than then out up down off new all more most what why how who when where
which will would can could should official video videos full episode ep part live trailer song songs music lyric
lyrical ft feat hd 4k shorts short reaction reacts react day days time first last best top one two 2024 2025 2026
ka ki ke hai ho se ko me mein aur bhi""".split())

_cache = {}


def _get(params):
    url = API + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


def _seconds(iso):
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def _fetch_region(region, category, key, n=50):
    params = {"part": "snippet,statistics,contentDetails", "chart": "mostPopular",
              "regionCode": region, "maxResults": n, "key": key}
    if category != "0":
        params["videoCategoryId"] = category
    items = _get(params).get("items", [])
    out = []
    for it in items:
        sn, st = it.get("snippet", {}), it.get("statistics", {})
        thumbs = sn.get("thumbnails", {})
        thumb = (thumbs.get("high") or thumbs.get("medium") or thumbs.get("default") or {}).get("url", "")
        out.append({
            "id": it["id"], "title": sn.get("title", ""), "channel": sn.get("channelTitle", ""),
            "published": sn.get("publishedAt", ""), "tags": sn.get("tags", []), "thumb": thumb,
            "views": int(st.get("viewCount", 0) or 0), "seconds": _seconds(it.get("contentDetails", {}).get("duration")),
            "regions": [region],
        })
    return out


def get_trending(region_label, category_label, long_only, limit=10):
    """Returns (videos, note). Raises RuntimeError with a friendly message on setup problems."""
    key = os.environ.get("YOUTUBE_API_KEY")
    if not key:
        raise RuntimeError("Add a YOUTUBE_API_KEY to .env (or Space secrets) to see trending videos.")
    region = REGIONS.get(region_label, "IN")
    category = CATEGORIES.get(category_label, "0")
    ck = (region, category)
    if ck in _cache and time.time() - _cache[ck][0] < 900:
        videos = _cache[ck][1]
    else:
        regions = GLOBAL_REGIONS if region == "GLOBAL" else [region]
        merged, errors = {}, 0
        for r in regions:
            try:
                for v in _fetch_region(r, category, key, 50 if region != "GLOBAL" else 25):
                    if v["id"] in merged:
                        merged[v["id"]]["regions"].append(r)
                    else:
                        merged[v["id"]] = v
            except urllib.error.HTTPError as ex:
                errors += 1
                if ex.code == 403:
                    raise RuntimeError("YouTube refused the API key (403). Check the key and that "
                                       "YouTube Data API v3 is enabled.") from ex
            except Exception:
                errors += 1
        if not merged:
            raise RuntimeError("No trending videos found for this country/category combination.")
        videos = sorted(merged.values(), key=lambda v: (len(v["regions"]), v["views"]), reverse=True)
        _cache[ck] = (time.time(), videos)
    if long_only:
        videos = [v for v in videos if v["seconds"] >= 300]
    return videos[:limit]


def keywords(videos, k=8):
    words = Counter()
    for v in videos:
        text = v["title"] + " " + " ".join(v.get("tags", [])[:8])
        for w in re.findall(r"[^\W\d_][\w'-]{2,}", text.lower()):
            if w not in STOP:
                words[w] += 1
    return [w for w, c in words.most_common(k) if c >= 2] or [w for w, _ in words.most_common(k)]


# ---------- rendering ----------
def _fmt_views(n):
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if n >= div:
            return f"{n / div:.1f}".rstrip("0").rstrip(".") + suf
    return str(n)


def _fmt_len(s):
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def _ago(iso):
    try:
        t = datetime.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return ""
    d = datetime.datetime.now(datetime.timezone.utc) - t
    if d.days >= 1:
        return f"{d.days} day{'s' if d.days > 1 else ''} ago"
    hrs = d.seconds // 3600
    return f"{hrs} hour{'s' if hrs != 1 else ''} ago" if hrs else "just now"


def render(videos, region_label):
    if not videos:
        return '<div class="tr-empty">No videos match these filters. Try another category or untick "Long videos only".</div>'
    kws = keywords(videos)
    chips = "".join(f'<span class="chip">{html.escape(w)}</span>' for w in kws)
    total = sum(v["views"] for v in videos)
    head = (f'<div class="tr-head"><div class="stats">'
            f'<div class="stat"><b>{len(videos)}</b><span>Videos</span></div>'
            f'<div class="stat"><b>{_fmt_views(total)}</b><span>Total views</span></div>'
            f'<div class="stat"><b>{_fmt_len(sum(v["seconds"] for v in videos) // max(len(videos), 1))}</b>'
            f'<span>Avg length</span></div></div>'
            f'<div class="kw"><span class="kw-l">Topics showing up</span>{chips}</div></div>')
    cards = []
    for i, v in enumerate(videos, 1):
        flags = " ".join(FLAGS.get(r, r) for r in v["regions"][:6]) if region_label.startswith("Global") else ""
        cards.append(
            f'<a class="tr-card" href="https://www.youtube.com/watch?v={html.escape(v["id"])}" target="_blank" rel="noopener">'
            f'<div class="tr-thumb" style="background-image:url(\'{html.escape(v["thumb"])}\')">'
            f'<span class="rank">{i:02d}</span><span class="len">{_fmt_len(v["seconds"])}</span></div>'
            f'<div class="tr-body"><div class="tr-title">{html.escape(v["title"])}</div>'
            f'<div class="tr-meta">{html.escape(v["channel"])}</div>'
            f'<div class="tr-meta"><b>{_fmt_views(v["views"])}</b> views · {_ago(v["published"])}'
            f'{" · " + flags if flags else ""}</div></div></a>'
        )
    return head + f'<div class="tr-grid">{"".join(cards)}</div>'
