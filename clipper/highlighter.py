"""Step 3: the 'brain'. An LLM reads the transcript and picks the most viral moments."""
import json
import logging
import os

from openai import OpenAI

log = logging.getLogger(__name__)

SYSTEM = """You are an expert short-form video editor who finds viral moments in long videos.
A great clip: strong hook in the first 2 seconds, one complete idea or story, a payoff
(insight, joke, hot take, surprising fact), and makes sense WITHOUT the rest of the video.
Avoid intros, outros, sponsor reads and moments that depend on visuals you can't see.
Reply with JSON only."""

USER = """Video title: {title}

Transcript chunk (each line is [start-end seconds] text):
{transcript}

Pick up to {per_chunk} best clips from THIS chunk, each {min_s}-{max_s} seconds long.
Use timestamps exactly as they appear. Return:
{{"clips": [{{"start": <sec>, "end": <sec>, "score": <1-100 virality>,
  "title": "<catchy Shorts title, max 80 chars, no hashtags>",
  "description": "<1-2 sentence description>"}}]}}
If nothing is good, return {{"clips": []}}."""


def _chunks(segments, max_chars=12000):
    chunk, size = [], 0
    for s in segments:
        line = f"[{s['start']:.1f}-{s['end']:.1f}] {s['text']}"
        if size + len(line) > max_chars and chunk:
            yield chunk
            chunk, size = [], 0
        chunk.append(line)
        size += len(line) + 1
    if chunk:
        yield chunk


def _snap(clip, segments, min_s, max_s):
    """Snap LLM timestamps to real sentence boundaries and enforce length limits."""
    try:
        s, e = float(clip["start"]), float(clip["end"])
    except (KeyError, TypeError, ValueError):
        return None
    starts = [x["start"] for x in segments]
    ends = [x["end"] for x in segments]
    s = max([t for t in starts if t <= s + 0.5], default=starts[0])
    e = min([t for t in ends if t >= e - 0.5], default=ends[-1])
    if e - s > max_s:
        cand = [t for t in ends if s + min_s <= t <= s + max_s]
        e = max(cand) if cand else s + max_s
    if e - s < min_s:
        cand = [t for t in ends if t >= s + min_s]
        e = min(cand) if cand else s + min_s
        e = min(e, s + max_s)
    if e <= s:
        return None
    return {**clip, "start": round(s, 2), "end": round(e, 2), "score": float(clip.get("score", 50))}


def find_highlights(segments, title, n, min_s, max_s, llm_cfg):
    if not segments:
        return []
    client = OpenAI(
        base_url=llm_cfg.get("base_url"),
        api_key=os.environ.get(llm_cfg.get("api_key_env", "LLM_API_KEY"), ""),
        max_retries=6,  # backs off automatically on free-tier rate limits
    )
    candidates = []
    for lines in _chunks(segments):
        prompt = USER.format(
            title=title, transcript="\n".join(lines), per_chunk=2, min_s=min_s, max_s=max_s
        )
        try:
            resp = client.chat.completions.create(
                model=llm_cfg["model"],
                messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
                temperature=0.4,
                response_format={"type": "json_object"},
            )
            data = json.loads(resp.choices[0].message.content)
            candidates.extend(data.get("clips", []))
        except Exception as ex:  # one bad chunk shouldn't kill the whole video
            log.warning("LLM chunk failed: %s", ex)

    snapped = [c for c in (_snap(c, segments, min_s, max_s) for c in candidates) if c]
    snapped.sort(key=lambda c: c["score"], reverse=True)

    picked = []
    for c in snapped:  # drop overlapping clips, keep highest scores
        if all(c["end"] <= p["start"] or c["start"] >= p["end"] for p in picked):
            picked.append(c)
        if len(picked) >= n:
            break
    log.info("Picked %d clips from %d candidates", len(picked), len(candidates))
    return picked
