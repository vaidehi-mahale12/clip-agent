"""The agent loop: watch -> download -> transcribe -> pick -> edit -> post.

Usage:
  python -m clipper auth                 # one-time YouTube login
  python -m clipper clip <url> [--no-upload]
  python -m clipper run                  # one pass over all channels
  python -m clipper watch                # run forever (fully automatic)
"""
import argparse
import json
import logging
import re
import time
from pathlib import Path

import yaml
from dotenv import load_dotenv

from . import editor, fetcher, highlighter, transcriber, uploader
from .db import DB

log = logging.getLogger("clipper")
ROOT = Path(__file__).resolve().parent.parent


def load_config():
    load_dotenv(ROOT / ".env")
    path = ROOT / "config.yaml"
    if not path.exists():
        raise SystemExit("config.yaml not found. Copy config.example.yaml to config.yaml first.")
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def slug(text, n=40):
    return re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-")[:n].lower() or "clip"


def process_video(url, cfg, db):
    work = ROOT / cfg["paths"]["work_dir"]
    info = fetcher.get_info(url)
    vid, title = info["id"], info.get("title", "")
    duration = info.get("duration") or 0
    if duration < cfg.get("min_source_minutes", 5) * 60:
        log.info("Skipping %s (too short / already a Short)", title)
        db.set_video(vid, title, "skipped")
        return
    if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming"):
        log.info("Skipping %s (live stream not finished)", title)
        return  # not marked seen -> retried next pass

    log.info("Processing: %s", title)
    src = fetcher.download(url, work / "sources")
    cache = work / "transcripts" / f"{vid}.json"
    if cache.exists():  # don't re-transcribe the same video on re-runs
        segments = json.loads(cache.read_text(encoding="utf-8"))
        log.info("Using saved transcript (%d segments)", len(segments))
    else:
        segments = transcriber.transcribe(src, cfg.get("whisper_model", "small"), cfg.get("transcribe"))
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(segments), encoding="utf-8")
    clips = highlighter.find_highlights(
        segments, title, cfg["clips_per_video"], cfg["clip_min_seconds"],
        cfg["clip_max_seconds"], cfg["llm"],
    )
    words = [w for s in segments for w in s["words"]]
    credit = cfg.get("credit_template", "").format(title=title, url=info.get("webpage_url", url),
                                                   channel=info.get("channel", ""))
    for i, c in enumerate(clips, 1):
        out = work / "clips" / vid / f"{i:02d}-{slug(c.get('title', ''))}.mp4"
        try:
            editor.make_short(src, c["start"], c["end"], words, out, cfg.get("layout", "crop"))
            desc = (c.get("description", "") + "\n\n" + credit).strip()
            db.add_clip(vid, out, c.get("title", title), desc, c["start"], c["end"], c["score"])
        except Exception as ex:
            log.error("Clip %d failed: %s", i, ex)

    db.set_video(vid, title, "done")
    if not cfg.get("keep_source_videos", False):
        src.unlink(missing_ok=True)


def upload_pending(cfg, db, interactive=False):
    yt = cfg["youtube"]
    room = yt["max_uploads_per_day"] - db.uploads_last_24h()
    batch = min(room, yt.get("uploads_per_run", 1))
    pending = db.pending_clips()
    if not pending or batch <= 0:
        log.info("Uploads: %d pending, %d slots left today", len(pending), max(room, 0))
        return
    service = uploader.get_service(ROOT / yt["client_secret"], ROOT / yt["token_file"], interactive)
    for clip in pending[:batch]:
        path = Path(clip["path"])
        if not path.exists():
            db.mark_clip_error(clip["id"], "file missing")
            continue
        try:
            yt_id = uploader.upload(service, path, clip["title"], clip["description"],
                                    yt.get("tags", []), str(yt.get("category_id", "22")),
                                    yt.get("privacy", "public"))
            db.mark_uploaded(clip["id"], yt_id)
        except Exception as ex:
            log.error("Upload failed for %s: %s", path.name, ex)
            if "quota" in str(ex).lower():
                break  # try again next run
            db.mark_clip_error(clip["id"], ex)


def run_once(cfg, db):
    for ch in cfg.get("channels", []):
        try:
            videos = fetcher.latest_videos(ch, cfg.get("only_videos_newer_than_days", 3))
        except Exception as ex:
            log.error("Feed failed for %s: %s", ch, ex)
            continue
        for v in videos:
            if db.seen(v["id"]):
                continue
            try:
                process_video(v["url"], cfg, db)
            except Exception as ex:
                log.exception("Failed on %s: %s", v["title"], ex)
                db.set_video(v["id"], v["title"], "failed")
    upload_pending(cfg, db)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="clipper")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("auth")
    c = sub.add_parser("clip")
    c.add_argument("url")
    c.add_argument("--no-upload", action="store_true")
    sub.add_parser("run")
    sub.add_parser("watch")
    args = p.parse_args()

    cfg = load_config()
    db = DB(ROOT / cfg["paths"]["work_dir"] / "clipper.db")

    if args.cmd == "auth":
        yt = cfg["youtube"]
        uploader.get_service(ROOT / yt["client_secret"], ROOT / yt["token_file"], interactive=True)
        log.info("YouTube login saved. You're good to go.")
    elif args.cmd == "clip":
        process_video(args.url, cfg, db)
        if not args.no_upload:
            upload_pending(cfg, db, interactive=True)
    elif args.cmd == "run":
        run_once(cfg, db)
    elif args.cmd == "watch":
        every = cfg.get("check_every_minutes", 60)
        log.info("Agent running. Checking every %d min. Ctrl+C to stop.", every)
        while True:
            try:
                run_once(cfg, db)
            except Exception as ex:
                log.exception("Run crashed, will retry: %s", ex)
            time.sleep(every * 60)


if __name__ == "__main__":
    main()
