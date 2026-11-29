"""Web UI for clip-agent.

Local:   python app.py   -> opens http://127.0.0.1:7860
Hosted:  Hugging Face Spaces runs this file automatically.

Env vars (put in .env locally, or as Space "Secrets" when hosted):
  LLM_API_KEY      required - Groq / OpenAI-compatible key
  APP_USERNAME     optional - with APP_PASSWORD, puts a login in front of the app
  APP_PASSWORD
  DEMO_MODE=1      hides the "Post to YouTube" button (use this when hosted)
  MAX_VIDEO_MINUTES  default 60
  LLM_MODEL / LLM_BASE_URL / WHISPER_MODEL  optional overrides of config.yaml
"""
import logging
import os
import subprocess
import traceback
import uuid
from pathlib import Path

import gradio as gr
import yaml
from dotenv import load_dotenv

from clipper import editor, fetcher, highlighter, transcriber, trending

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
from clipper import google_auth  # noqa: E402  (needs env loaded first)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

MAX_SLOTS = 5
DEMO = os.environ.get("DEMO_MODE", "0") == "1"
MAX_MINUTES = float(os.environ.get("MAX_VIDEO_MINUTES", "60"))


def load_cfg():
    path = ROOT / "config.yaml"
    if not path.exists():
        path = ROOT / "config.example.yaml"
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    if os.environ.get("LLM_MODEL"):
        cfg["llm"]["model"] = os.environ["LLM_MODEL"]
    if os.environ.get("LLM_BASE_URL"):
        cfg["llm"]["base_url"] = os.environ["LLM_BASE_URL"]
    if os.environ.get("WHISPER_MODEL"):
        cfg["whisper_model"] = os.environ["WHISPER_MODEL"]
    return cfg


CFG = load_cfg()


# ---------- helpers ----------
def mmss(t):
    t = int(t)
    return f"{t // 60}:{t % 60:02d}"


def srt_ts(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def save_transcript(segments, folder: Path):
    txt = folder / "transcript.txt"
    srt = folder / "transcript.srt"
    lines = [f"[{mmss(s['start'])}] {s['text']}" for s in segments]
    txt.write_text("\n".join(lines), encoding="utf-8")
    srt.write_text(
        "\n".join(
            f"{i}\n{srt_ts(s['start'])} --> {srt_ts(s['end'])}\n{s['text']}\n"
            for i, s in enumerate(segments, 1)
        ),
        encoding="utf-8",
    )
    return "\n".join(lines), [str(txt), str(srt)]


def duration_of(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True,
    )
    try:
        return float(out.stdout.strip())
    except ValueError:
        return 0.0


# ---------- step tracker ----------
STEPS = [
    ("Get video", "Load the upload or download the link"),
    ("Transcribe", "Speech to text with word timings"),
    ("Find moments", "AI picks the strongest segments"),
    ("Render", "Crop to 9:16 and burn in captions"),
    ("Done", "Preview, download or post"),
]


def stepper(step, failed=False, stats=None):
    """step = index of the current step (0-4); 5 = everything finished; -1 = idle."""
    cards = []
    for i, (name, desc) in enumerate(STEPS):
        if step >= 5 or i < step:
            cls, icon = "done", '<span class="ic ok">&#10003;</span>'
        elif i == step:
            cls, icon = ("fail", '<span class="ic">!</span>') if failed else ("active", '<span class="spin"></span>')
        else:
            cls, icon = "todo", ""
        cards.append(
            f'<div class="card {cls}"><div class="top"><span class="n">0{i + 1}</span>{icon}</div>'
            f'<div class="name">{name}</div><div class="desc">{desc}</div></div>'
        )
    html = f'<div class="steps">{"".join(cards)}</div>'
    if stats:
        html += '<div class="stats">' + "".join(
            f'<div class="stat"><b>{v}</b><span>{k}</span></div>' for k, v in stats
        ) + "</div>"
    return html


THEME = gr.themes.Base(
    primary_hue=gr.themes.colors.violet,
    neutral_hue=gr.themes.colors.zinc,
    font=[gr.themes.GoogleFont("Inter"), "ui-sans-serif", "system-ui", "sans-serif"],
    font_mono=[gr.themes.GoogleFont("JetBrains Mono"), "ui-monospace", "monospace"],
    radius_size=gr.themes.sizes.radius_sm,
).set(
    body_background_fill_dark="#050507",
    background_fill_primary_dark="#0a0810",
    background_fill_secondary_dark="#0d0a16",
    block_background_fill_dark="rgba(12,9,20,0.85)",
    block_border_color_dark="#2a2140",
    block_label_background_fill_dark="#140f22",
    block_label_text_color_dark="#b9a7f0",
    input_background_fill_dark="#08060d",
    border_color_primary_dark="#2a2140",
    button_primary_background_fill_dark="#6d28d9",
    button_primary_background_fill_hover_dark="#7c3aed",
    button_primary_text_color_dark="#ffffff",
    button_secondary_background_fill_dark="#140f22",
    button_secondary_border_color_dark="#2a2140",
)

CSS = """
body, gradio-app {
  background:
    radial-gradient(700px 420px at 88% -40px, rgba(124,58,237,.38), transparent 70%),
    radial-gradient(520px 520px at 0% 55%, rgba(109,40,217,.16), transparent 70%),
    #050507 !important;
}
.gradio-container { max-width: 1240px !important; background: transparent !important; }

#nav { display: flex; justify-content: space-between; align-items: center; padding: 6px 2px 0; }
#nav .logo { font-weight: 700; letter-spacing: .06em; color: #fff; font-size: 14px; display: flex; gap: 10px; align-items: center; }
#nav .logo i { width: 10px; height: 10px; background: #8b5cf6; border-radius: 2px; transform: rotate(45deg);
               box-shadow: 0 0 12px #8b5cf6; display: inline-block; }
#nav .links { display: flex; gap: 26px; font-size: 13px; color: #a1a1aa; }
#hero h1 { font-size: 46px; font-weight: 400; letter-spacing: -0.02em; line-height: 1.12; margin: 34px 0 14px; color: #fff; }
#hero h1 em { font-style: normal; color: #b69cff; }
#hero p { color: #a1a1aa; font-size: 15px; max-width: 620px; margin: 0 0 8px; }

.steps { display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px; margin: 10px 0 4px; }
@media (max-width: 900px) { .steps { grid-template-columns: repeat(2, 1fr); } }
.card { border: 1px solid #2a2140; background: rgba(10,8,18,.8); border-radius: 6px; padding: 14px 16px 16px;
        transition: all .25s; min-height: 108px; }
.card .top { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }
.card .n { font: 500 12px 'JetBrains Mono', monospace; color: #6b5f8a; }
.card .name { font-size: 13px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; color: #e4e4e7; }
.card .desc { font-size: 12px; color: #8b8798; margin-top: 6px; line-height: 1.45; }
.card.done { border-color: #4c2f8f; }
.card.done .n { color: #a78bfa; }
.card.active { background: linear-gradient(135deg, #6d28d9, #7c3aed); border-color: #8b5cf6;
               box-shadow: 0 10px 40px -10px rgba(124,58,237,.8); }
.card.active .n, .card.active .name { color: #fff; }
.card.active .desc { color: #e9ddff; }
.card.fail { border-color: #b91c1c; }
.card.fail .name, .card.fail .ic { color: #f87171; }
.ic { font-size: 13px; font-weight: 700; }
.ic.ok { color: #a78bfa; }
.spin { width: 14px; height: 14px; border: 2px solid rgba(255,255,255,.35); border-top-color: #fff;
        border-radius: 50%; animation: spin .8s linear infinite; display: inline-block; }
@keyframes spin { to { transform: rotate(360deg); } }

.stats { display: flex; margin: 20px 0 2px; flex-wrap: wrap; row-gap: 10px; }
.stat { display: flex; align-items: baseline; gap: 8px; padding: 0 22px; border-left: 1px solid #2a2140; }
.stat:first-child { padding-left: 2px; border-left: none; }
.stat b { font-size: 26px; font-weight: 500; color: #b69cff; }
.stat span { font-size: 12px; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: #e4e4e7; }

.acct { display: flex; gap: 12px; align-items: center; font-size: 13.5px; color: #c4c4cc; padding: 6px 2px; flex-wrap: wrap; }
.acct b { color: #b69cff; }
.acct a { color: #b69cff; }
.acct a.gbtn { background: #fff; color: #1f1f1f !important; font-weight: 600; padding: 8px 14px; border-radius: 6px;
               text-decoration: none; }
#main-tabs > div > button[role="tab"], #main-tabs button[role="tab"] { font-size: 15px; font-weight: 600; }
.tr-intro { color: #a1a1aa; font-size: 14px; margin: 6px 2px 2px; }
.tr-empty { color: #a1a1aa; padding: 28px; border: 1px dashed #2a2140; border-radius: 6px; text-align: center; }
.tr-head { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 14px; margin: 4px 0 16px; }
.tr-head .stats { margin: 0; }
.kw { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.kw-l { font-size: 11px; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: #6b5f8a; margin-right: 4px; }
.chip { font-size: 12.5px; color: #d8ccff; border: 1px solid #3b2a66; background: #140f22; padding: 4px 10px; border-radius: 999px; }
.tr-grid { display: grid; grid-template-columns: repeat(5, 1fr); gap: 14px; }
@media (max-width: 1100px) { .tr-grid { grid-template-columns: repeat(3, 1fr); } }
@media (max-width: 700px) { .tr-grid { grid-template-columns: repeat(1, 1fr); } }
.tr-card { display: block; border: 1px solid #2a2140; background: rgba(10,8,18,.85); border-radius: 6px; overflow: hidden;
           text-decoration: none !important; transition: border-color .2s, transform .2s; }
.tr-card:hover { border-color: #8b5cf6; transform: translateY(-2px); }
.tr-thumb { aspect-ratio: 16/9; background: #140f22 center/cover no-repeat; position: relative; }
.tr-thumb .rank { position: absolute; top: 8px; left: 8px; font: 600 12px 'JetBrains Mono', monospace; color: #fff;
                  background: #6d28d9; padding: 2px 7px; border-radius: 4px; }
.tr-thumb .len { position: absolute; bottom: 8px; right: 8px; font: 500 11.5px 'JetBrains Mono', monospace; color: #fff;
                 background: rgba(0,0,0,.75); padding: 2px 6px; border-radius: 4px; }
.tr-body { padding: 10px 12px 12px; }
.tr-title { color: #f4f4f5; font-size: 13.5px; font-weight: 600; line-height: 1.35; display: -webkit-box;
            -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; margin-bottom: 6px; }
.tr-meta { color: #8b8798; font-size: 12px; margin-top: 2px; }
.tr-meta b { color: #b69cff; font-weight: 600; }
#go-btn { font-weight: 600; box-shadow: 0 10px 30px -10px rgba(124,58,237,.9); }
#log textarea { font-family: 'JetBrains Mono', monospace !important; font-size: 12.5px !important;
                color: #d4d4d8 !important; line-height: 1.7 !important; }
button[role="tab"][aria-selected="true"] { color: #b69cff !important; }
"""
FORCE_DARK = "() => { document.body.classList.add('dark'); }"
HEAD = ""


# ---------- main job ----------
def make_clips(file_path, url, n, min_s, max_s, layout, model_size, engine):
    log = []
    state = {"transcript": "", "tfiles": None, "md": "", "videos": [], "cfiles": None, "clips": [],
             "step": 0, "failed": False, "lines": 0}

    def say(msg):
        log.append(msg)
        if msg.startswith("✗"):
            state["failed"] = True

    def emit():
        vids = state["videos"] + [None] * (MAX_SLOTS - len(state["videos"]))
        choices = [f"{i}. {c['title']}" for i, c in enumerate(state["clips"], 1)]
        return [
            stepper(state["step"], state["failed"], [
                ("Clips", len(state["clips"])),
                ("Total", mmss(sum(c["end"] - c["start"] for c in state["clips"]))),
                ("Lines", state["lines"]),
            ] if state["step"] >= 5 else None),
            "\n".join(log),
            state["transcript"],
            state["tfiles"],
            state["md"],
            *[gr.Video(value=v, visible=v is not None) for v in vids],
            state["cfiles"],
            state["clips"],
            gr.Dropdown(choices=choices, value=choices[0] if choices else None),
        ]

    try:
        if min_s >= max_s:
            say("✗ Min length must be smaller than max length.")
            yield emit()
            return
        if not os.environ.get(CFG["llm"].get("api_key_env", "LLM_API_KEY")):
            say("✗ No LLM_API_KEY set. Add it to .env (local) or Space secrets (hosted).")
            yield emit()
            return

        job = ROOT / "data" / "ui" / uuid.uuid4().hex[:8]
        job.mkdir(parents=True, exist_ok=True)

        # 1. get the video
        if file_path:
            src = Path(file_path)
            title = src.stem
            say(f"→ Using uploaded file: {src.name}")
        elif url and url.strip():
            say("→ Downloading from YouTube...")
            yield emit()
            try:
                info = fetcher.get_info(url.strip())
                title = info.get("title", "video")
                src = fetcher.download(url.strip(), job)
            except Exception as ex:
                say(f"✗ Download failed: {str(ex)[:200]}")
                say("  hint: YouTube often blocks downloads from cloud servers. Try uploading the video file instead.")
                yield emit()
                return
            say(f"✓ Downloaded: {title}")
        else:
            say("✗ Upload a video or paste a YouTube link first.")
            yield emit()
            return

        dur = duration_of(src)
        if dur > MAX_MINUTES * 60:
            say(f"✗ Video is {mmss(dur)} long. Max allowed here is {int(MAX_MINUTES)} min.")
            yield emit()
            return

        # 2. transcribe
        state["step"] = 1
        fast = engine.startswith("Groq")
        say(f"→ Transcribing {mmss(dur)} of audio " + ("with Groq Whisper (fast)..." if fast
            else f"locally with Whisper '{model_size}' (slow on CPU)..."))
        yield emit()
        segments = transcriber.transcribe(src, model_size, {**(CFG.get("transcribe") or {}), "engine": "groq" if fast else "local"})
        state["transcript"], state["tfiles"] = save_transcript(segments, job)
        state["lines"] = len(segments)
        say(f"✓ Transcript ready ({len(segments)} lines). See the Transcript tab.")
        yield emit()

        # 3. pick moments
        state["step"] = 2
        say("→ AI is picking the best moments...")
        yield emit()
        clips = highlighter.find_highlights(segments, title, int(n), int(min_s), int(max_s), CFG["llm"])
        if not clips:
            state["failed"] = True
            say("! The AI found no good clips (or the LLM call failed - check the terminal logs).")
            yield emit()
            return
        say(f"✓ Picked {len(clips)} clips.")

        # 4. render
        state["step"] = 3
        words = [w for s in segments for w in s["words"]]
        md_parts, files = [], []
        for i, c in enumerate(clips, 1):
            say(f"→ Rendering clip {i}/{len(clips)}...")
            yield emit()
            out = job / f"clip-{i:02d}.mp4"
            editor.make_short(src, c["start"], c["end"], words, out, layout)
            c["path"] = str(out)
            c.setdefault("title", f"Clip {i}")
            state["clips"].append(c)
            state["videos"].append(str(out))
            files.append(str(out))
            md_parts.append(
                f"**{i}. {c['title']}**  \n`{mmss(c['start'])}–{mmss(c['end'])}` · score {int(c['score'])}  \n"
                f"{c.get('description', '')}"
            )
            state["md"] = "\n\n".join(md_parts)
            state["cfiles"] = files
        state["step"] = 5
        say("✓ Done. Preview and download your clips.")
        yield emit()

    except Exception as ex:
        traceback.print_exc()
        say(f"✗ Error: {str(ex)[:300]}")
        yield emit()


def account_html(request: gr.Request):
    """Shows who the clip will be posted for, with sign in / sign out links."""
    if google_auth.enabled():
        sid = google_auth.sid_from_cookie_header(request.headers.get("cookie") if request else None)
        user = google_auth.user_for(sid)
        if user:
            return (f'<div class="acct">Posting to <b>{user["channel"]}</b>'
                    f'<a href="/logout" target="_top">Sign out</a></div>')
        return ('<div class="acct"><a class="gbtn" href="/login" target="_top">Sign in with Google</a>'
                '<span>to post to your own YouTube channel. Sign in <b>before</b> generating clips, '
                'because signing in reloads the page.</span></div>')
    if (ROOT / CFG["youtube"]["token_file"]).exists():
        return '<div class="acct">Posting to the channel saved on this computer</div>'
    return '<div class="acct">YouTube posting is not set up on this server</div>'


def post_clip(choice, clips, request: gr.Request):
    if DEMO:
        return "Posting is turned off in this demo."
    if not choice or not clips:
        return "Make some clips first."
    idx = int(choice.split(".", 1)[0]) - 1
    clip = clips[idx]
    try:
        from googleapiclient.discovery import build

        from clipper import uploader

        yt = CFG["youtube"]
        if google_auth.enabled():
            sid = google_auth.sid_from_cookie_header(request.headers.get("cookie") if request else None)
            creds = google_auth.credentials_for(sid)
            if not creds:
                return "Sign in with Google first (button above)."
            service = build("youtube", "v3", credentials=creds)
        else:
            service = uploader.get_service(ROOT / yt["client_secret"], ROOT / yt["token_file"], interactive=False)
        vid = uploader.upload(
            service, Path(clip["path"]), clip["title"], clip.get("description", ""),
            yt.get("tags", []), str(yt.get("category_id", "22")), yt.get("privacy", "public"),
        )
        return (f"✓ Posted: https://youtube.com/shorts/{vid}  \n"
                "It may show as private until the app passes Google's YouTube API audit.")
    except Exception as ex:
        return f"✗ Upload failed: {str(ex)[:300]}"


def show_trending(region, category, long_only):
    try:
        vids = trending.get_trending(region, category, long_only, limit=10)
        return trending.render(vids, region)
    except RuntimeError as ex:
        return f'<div class="tr-empty">{ex}</div>'
    except Exception as ex:
        logging.exception("trending failed")
        return f'<div class="tr-empty">Could not load trending videos right now ({str(ex)[:120]}).</div>'


# ---------- layout ----------
with gr.Blocks(title="Mama's Clipping Agent") as demo:
    gr.HTML(
        '<div id="nav"><div class="logo"><i></i>MAMA&#39;S CLIPPING AGENT</div>'
        '<div class="links"><span>Made by Vaidehi Mahale</span>'
        '<a href="https://github.com/vaidehi-mahale12" target="_blank" style="color:#b69cff">GitHub ↗</a></div></div>'
        '<div id="hero"><h1><em>Mama&#39;s Clipping Agent:</em><br>turn long videos into Shorts</h1>'
        "<p>Upload a video or paste a YouTube link. The agent transcribes it, finds the strongest "
        "moments, and renders vertical clips with captions.</p></div>"
    )
    with gr.Tabs(elem_id="main-tabs"):
        with gr.Tab("Create clips"):
            steps_html = gr.HTML(stepper(-1))
            with gr.Row():
                with gr.Column(scale=1):
                    with gr.Tab("Upload video"):
                        file_in = gr.File(label="Video file (mp4, mov, mkv...)", file_types=["video"], type="filepath")
                    with gr.Tab("YouTube link"):
                        url_in = gr.Textbox(label="YouTube URL", placeholder="https://www.youtube.com/watch?v=...")
                    with gr.Accordion("Settings", open=False):
                        n_in = gr.Slider(1, MAX_SLOTS, value=min(CFG.get("clips_per_video", 3), MAX_SLOTS), step=1,
                                         label="Number of clips")
                        min_in = gr.Slider(10, 60, value=CFG.get("clip_min_seconds", 20), step=1, label="Min length (sec)")
                        max_in = gr.Slider(15, 180, value=CFG.get("clip_max_seconds", 59), step=1, label="Max length (sec)")
                        layout_in = gr.Radio(["crop", "blur"], value=CFG.get("layout", "crop"), label="Layout",
                                             info="crop = zoom on the centre · blur = full frame on blurred background")
                        engine_in = gr.Radio(["Groq (fast, cloud)", "Local (slow, offline)"], value="Groq (fast, cloud)",
                                             label="Transcription",
                                             info="Groq sends the audio to Groq's Whisper. Falls back to local if it fails.")
                        model_in = gr.Dropdown(["tiny", "base", "small", "medium"],
                                               value=CFG.get("whisper_model", "small"), label="Local Whisper model",
                                               info="bigger = more accurate but slower")
                    go = gr.Button("Generate clips", variant="primary", size="lg", elem_id="go-btn")
                    log_box = gr.Textbox(label="Log", lines=10, interactive=False, elem_id="log")

                with gr.Column(scale=2):
                    with gr.Tab("Clips"):
                        clips_md = gr.Markdown()
                        with gr.Row():
                            videos = [gr.Video(label=f"Clip {i + 1}", visible=False, height=480) for i in range(MAX_SLOTS)]
                        clip_files = gr.File(label="Download clips", file_count="multiple", interactive=False)
                        with gr.Group(visible=not DEMO):
                            gr.Markdown("**Post to YouTube Shorts**")
                            acct = gr.HTML()
                            pick = gr.Dropdown(label="Clip to post", choices=[])
                            post_btn = gr.Button("Post selected clip")
                            post_out = gr.Markdown()
                    with gr.Tab("Transcript"):
                        transcript_box = gr.Textbox(label="Transcript", lines=22, interactive=False)
                        transcript_files = gr.File(label="Download transcript (.txt / .srt)", file_count="multiple",
                                                   interactive=False)

        with gr.Tab("Trending") as trend_tab:
            gr.HTML('<div class="tr-intro">What is popular on YouTube right now. Use it for ideas: topics, '
                    'titles, lengths and formats that are working. Don\'t re-upload other people\'s videos.</div>')
            with gr.Row(equal_height=True):
                tr_region = gr.Dropdown(list(trending.REGIONS), value="India", label="Country", scale=2)
                tr_cat = gr.Dropdown(list(trending.CATEGORIES), value="All", label="Category", scale=2)
                tr_long = gr.Checkbox(value=False, label="Long videos only (5+ min)", scale=1)
                tr_btn = gr.Button("Refresh", variant="primary", scale=1)
            tr_out = gr.HTML('<div class="tr-empty">Loading...</div>')

    clips_state = gr.State([])

    go.click(
        make_clips,
        inputs=[file_in, url_in, n_in, min_in, max_in, layout_in, model_in, engine_in],
        outputs=[steps_html, log_box, transcript_box, transcript_files, clips_md, *videos, clip_files, clips_state, pick],
    )
    tr_inputs = [tr_region, tr_cat, tr_long]
    for ev in (tr_btn.click, trend_tab.select, tr_region.change, tr_cat.change, tr_long.change):
        ev(show_trending, inputs=tr_inputs, outputs=tr_out, concurrency_limit=5)  # don't wait behind clip jobs
    if not DEMO:
        post_btn.click(post_clip, inputs=[pick, clips_state], outputs=post_out)
        demo.load(account_html, inputs=None, outputs=acct, concurrency_limit=None)


if __name__ == "__main__":
    import uvicorn
    from fastapi import FastAPI

    user, pw = os.environ.get("APP_USERNAME"), os.environ.get("APP_PASSWORD")
    server = FastAPI()
    google_auth.add_routes(server)  # /login, /oauth2callback, /logout
    demo.queue(default_concurrency_limit=1)
    server = gr.mount_gradio_app(
        server, demo, path="/",
        auth=(user, pw) if user and pw else None,
        theme=THEME, css=CSS, head=HEAD, js=FORCE_DARK,
        allowed_paths=[str(ROOT / "data")],
    )
    on_hf = bool(os.environ.get("SPACE_ID"))
    print(f"* Open {google_auth.PUBLIC_URL if not on_hf else 'your Space URL'}")
    uvicorn.run(server, host="0.0.0.0" if on_hf else "127.0.0.1", port=7860)
