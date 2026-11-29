"""Step 1: find new videos (via channel RSS) and download them (via yt-dlp)."""
import datetime
import logging
from pathlib import Path

import feedparser
import yt_dlp

log = logging.getLogger(__name__)
FEED_URL = "https://www.youtube.com/feeds/videos.xml?channel_id={}"


def latest_videos(channel_id: str, newer_than_days: int):
    """Return recent uploads of a channel. RSS = no API key, no quota."""
    feed = feedparser.parse(FEED_URL.format(channel_id))
    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=newer_than_days)
    videos = []
    for e in feed.entries:
        published = datetime.datetime(*e.published_parsed[:6], tzinfo=datetime.timezone.utc)
        if published >= cutoff:
            videos.append({"id": e.yt_videoid, "title": e.title, "url": e.link})
    return videos


def get_info(url: str) -> dict:
    with yt_dlp.YoutubeDL({"quiet": True, "noplaylist": True}) as ydl:
        return ydl.extract_info(url, download=False)


def download(url: str, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    opts = {
        "format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080][ext=mp4]/b[height<=1080]/b",
        "outtmpl": str(out_dir / "%(id)s.%(ext)s"),
        "merge_output_format": "mp4",
        "quiet": True,
        "noplaylist": True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        path = Path(ydl.prepare_filename(info)).with_suffix(".mp4")
    if not path.exists():  # yt-dlp sometimes keeps a different extension
        matches = list(out_dir.glob(f"{info['id']}.*"))
        if not matches:
            raise FileNotFoundError(f"Download finished but file not found for {url}")
        path = matches[0]
    log.info("Downloaded %s", path.name)
    return path
