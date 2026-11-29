---
title: Clip Agent
emoji: 🎬
colorFrom: purple
colorTo: blue
sdk: gradio
sdk_version: 6.32.0
app_file: app.py
pinned: false
---

# CLIP//AGENT 🎬 → 📱

An AI agent that turns long videos into vertical, captioned Shorts — and can post them to YouTube: each user signs in with Google and posts to their own channel.

Web UI (cyberpunk themed, with a live step tracker) **or** a fully automatic background mode that watches YouTube channels.

## How it works

Think of it as a factory line — each worker does one job and hands it on:

```
 Video (upload, YouTube link, or new upload on a watched channel)
        │
 1. fetcher.py      download it                       (yt-dlp)
 2. transcriber.py  speech → text + word timings       (Groq Whisper, or faster-whisper locally)
 3. highlighter.py  LLM reads transcript, picks viral 20–59s moments
 4. editor.py       cut → 9:16 vertical → karaoke captions   (ffmpeg)
 5. uploader.py     post as a Short                    (YouTube Data API)
        │
 db.py  remembers what's done so nothing is processed/posted twice
```

## Run it locally

```bash
winget install ffmpeg                      # once (Windows)
python -m venv .venv
.venv\Scripts\activate                     # mac/linux: source .venv/bin/activate
pip install -r requirements.txt
copy config.example.yaml config.yaml       # mac/linux: cp
```
Create a `.env` file with your key (free at console.groq.com):
```
LLM_API_KEY=gsk_...
```

**Web UI:**
```bash
python app.py        # open http://127.0.0.1:7860
```

**Command line / automatic mode:**
```bash
python -m clipper clip "https://youtube.com/watch?v=..." --no-upload   # one video
python -m clipper auth      # one-time YouTube login (needs client_secret.json)
python -m clipper watch     # fully automatic: watch channels, clip, post
```

## Deploy (Hugging Face Spaces)
See [DEPLOY.md](DEPLOY.md). Hosted mode runs with `DEMO_MODE=1` (no posting) and an optional password.

## Environment variables
| Name | What |
|---|---|
| `LLM_API_KEY` | **required** – Groq/OpenAI-compatible API key |
| `APP_USERNAME`, `APP_PASSWORD` | optional login in front of the web UI |
| `DEMO_MODE=1` | hide the "Post to YouTube" panel |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Google **Web** OAuth client: enables "Sign in with Google" so each user posts to their own channel |
| `YOUTUBE_API_KEY` | plain Google API key for the **Trending** tab (1 quota unit per country) |
| `TRANSCRIBE_ENGINE` | `groq` (fast, default) or `local` |
| `PUBLIC_URL` | the app's public address, e.g. `https://you-clip-agent.hf.space` (default `http://127.0.0.1:7860`) |
| `WHISPER_MODEL` | `tiny` / `base` / `small` / `medium` |
| `MAX_VIDEO_MINUTES` | max upload length (default 60) |
| `LLM_MODEL`, `LLM_BASE_URL` | override the LLM in config |

## ⚠️ Gotchas

| Gotcha | Fix |
|---|---|
| YouTube API uploads from unverified projects are locked to **private** | Apply for the [YouTube API audit](https://support.google.com/youtube/contact/yt_api_form), or make clips public in YouTube Studio |
| OAuth app in "Testing" → login expires every 7 days | Re-run `python -m clipper auth`, or publish the app |
| Quota ≈ 6 uploads/day | Keep `max_uploads_per_day` ≤ 5 |
| YouTube blocks downloads from cloud servers | On the hosted demo, upload the video file instead of a link |
| Copyright | Only clip your own content or with permission |

## Tech
Python · Gradio · yt-dlp · faster-whisper · OpenAI-compatible LLM (Groq) · ffmpeg · YouTube Data API v3 · SQLite · Hugging Face Spaces
