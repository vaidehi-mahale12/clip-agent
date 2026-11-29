"""Step 4: cut the clip, make it vertical 9:16, burn in word-by-word captions."""
import logging
import subprocess
from pathlib import Path

log = logging.getLogger(__name__)

ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,88,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,7,3,2,60,60,520,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
HIGHLIGHT = "{\\c&H00FFFF&}"  # yellow (ASS colours are BGR)
WHITE = "{\\c&HFFFFFF&}"


def _ts(t: float) -> str:
    t = max(t, 0)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def write_captions(words, clip_start, clip_end, ass_path: Path, words_per_line=3):
    """Karaoke-style captions: 3 words on screen, the spoken one in yellow."""
    ws = [
        {"start": w["start"] - clip_start, "end": w["end"] - clip_start,
         "word": w["word"].replace("{", "").replace("}", "").upper()}
        for w in words
        if w["end"] > clip_start and w["start"] < clip_end
    ]
    lines = [ASS_HEADER]
    for i in range(0, len(ws), words_per_line):
        chunk = ws[i:i + words_per_line]
        for j, w in enumerate(chunk):
            st = w["start"]
            en = chunk[j + 1]["start"] if j + 1 < len(chunk) else w["end"]
            text = " ".join(
                f"{HIGHLIGHT}{x['word']}{WHITE}" if k == j else x["word"] for k, x in enumerate(chunk)
            )
            lines.append(f"Dialogue: 0,{_ts(st)},{_ts(en)},Default,,0,0,0,,{text}\n")
    ass_path.write_text("".join(lines), encoding="utf-8")


def make_short(src: Path, start: float, end: float, words, out_path: Path,
               layout: str = "crop", ffmpeg: str = "ffmpeg"):
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ass = out_path.with_suffix(".ass")
    write_captions(words, start, end, ass)

    if layout == "blur":
        # full frame in the middle, blurred copy filling the background (safe for any video)
        graph = (
            "[0:v]split[a][b];"
            "[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20[bg];"
            "[b]scale=1080:-2[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2,subtitles={ass.name}[v]"
        )
    else:
        # centre crop to 9:16 (best when the speaker is in the middle)
        graph = (
            "[0:v]crop=w=min(iw\\,ih*9/16):h=min(ih\\,iw*16/9),"
            f"scale=1080:1920,setsar=1,subtitles={ass.name}[v]"
        )

    cmd = [
        ffmpeg, "-y", "-ss", f"{start:.2f}", "-i", str(src.resolve()), "-t", f"{end - start:.2f}",
        "-filter_complex", graph, "-map", "[v]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
        out_path.name,
    ]
    # run inside the output folder so the subtitles path needs no escaping (Windows-safe)
    result = subprocess.run(cmd, cwd=out_path.parent, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed:\n{result.stderr[-1500:]}")
    ass.unlink(missing_ok=True)
    log.info("Rendered %s", out_path.name)
    return out_path
