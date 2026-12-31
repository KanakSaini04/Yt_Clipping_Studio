"""Animated word-by-word karaoke .ass and companion .srt subtitle generator."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def _fmt_srt_time(seconds: float) -> str:
    s = max(0.0, seconds)
    hrs = int(s // 3600)
    mins = int((s % 3600) // 60)
    secs = int(s % 60)
    ms = int(round((s - int(s)) * 1000))
    if ms >= 1000:
        ms -= 1000
        secs += 1
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def _fmt_ass_time(seconds: float) -> str:
    s = max(0.0, seconds)
    hrs = int(s // 3600)
    mins = int((s % 3600) // 60)
    secs = int(s % 60)
    cs = int(round((s - int(s)) * 100))
    if cs >= 100:
        cs -= 100
        secs += 1
    return f"{hrs}:{mins:02d}:{secs:02d}.{cs:02d}"


def _escape_ass(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def _extract_clip_words(
    transcript: dict[str, Any],
    clip_start: float,
    clip_end: float,
) -> list[dict[str, Any]]:
    words: list[dict[str, Any]] = []
    for w in transcript.get("words", []):
        ws = float(w["start"])
        we = float(w["end"])
        if we <= clip_start or ws >= clip_end:
            continue
        rel_s = max(0.0, ws - clip_start)
        rel_e = min(clip_end - clip_start, max(rel_s + 0.06, we - clip_start))
        token = str(w["word"]).strip()
        if token:
            words.append({"word": token, "start": rel_s, "end": rel_e})
    return words


def _chunk_words(words: list[dict[str, Any]], chunk_size: int) -> list[list[dict[str, Any]]]:
    chunks: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    for w in words:
        cur.append(w)
        ends_sentence = w["word"].endswith((".", "!", "?", ","))
        if len(cur) >= chunk_size or (ends_sentence and len(cur) >= 2):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def generate_captions(
    transcript: dict[str, Any],
    clip: dict[str, Any],
    out_dir: Path,
    cfg: dict[str, Any],
) -> tuple[Path, Path]:
    """Write captions.srt and animated karaoke captions.ass for a clip."""
    cap_cfg = cfg.get("captions", {})
    out_w = int(cfg.get("output_resolution", {}).get("width", 1080))
    out_h = int(cfg.get("output_resolution", {}).get("height", 1920))

    font_name = cap_cfg.get("font_name", "Arial Black")
    font_size = int(cap_cfg.get("font_size", 76))
    words_per_chunk = max(1, int(cap_cfg.get("words_per_chunk", 3)))
    primary = cap_cfg.get("primary_color", "&H00FFFFFF")
    highlight = cap_cfg.get("highlight_color", "&H0000E6FF")  # #FFE600 in ASS BGR
    outline = cap_cfg.get("outline_color", "&H00000000")
    outline_w = int(cap_cfg.get("outline_width", 6))
    shadow = int(cap_cfg.get("shadow", 3))
    margin_v = int(cap_cfg.get("margin_v", 420))
    uppercase = bool(cap_cfg.get("uppercase", True))

    words = _extract_clip_words(transcript, float(clip["start"]), float(clip["end"]))
    chunks = _chunk_words(words, words_per_chunk)

    srt_path = out_dir / "captions.srt"
    ass_path = out_dir / "captions.ass"

    # 1. Companion SRT
    srt_lines: list[str] = []
    for idx, ch in enumerate(chunks, start=1):
        text = " ".join(w["word"] for w in ch)
        srt_lines.append(
            f"{idx}\n{_fmt_srt_time(ch[0]['start'])} --> {_fmt_srt_time(ch[-1]['end'])}\n{text}\n"
        )
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    # 2. Animated word-by-word karaoke ASS (active word pops in yellow + subtle scale-up)
    ass_header = f"""[Script Info]
Title: Yt_Clipping Auto Captions
ScriptType: v4.00+
PlayResX: {out_w}
PlayResY: {out_h}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},{font_size},{primary},{highlight},{outline},&H80000000,-1,0,0,0,100,100,1,0,1,{outline_w},{shadow},2,60,60,{margin_v},1
Style: Hook,{font_name},{int(cfg.get('hook_banner', {}).get('font_size', 52))},&H00000000,&H00000000,&H0000E6FF,&HFF00E6FF,-1,0,0,0,100,100,1,0,3,18,0,8,70,70,190,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []

    # Optional 0-2.8s top hook banner
    hb_cfg = cfg.get("hook_banner", {})
    if hb_cfg.get("enabled", True) and clip.get("hook_title"):
        hb_dur = min(float(hb_cfg.get("duration_sec", 2.8)), float(clip["duration"]))
        hook_txt = _escape_ass(str(clip["hook_title"]).strip().upper())
        events.append(
            f"Dialogue: 2,{_fmt_ass_time(0.0)},{_fmt_ass_time(hb_dur)},Hook,,0,0,0,,"
            f"{{\\fad(120,200)}}{hook_txt}"
        )

    for ch in chunks:
        for active_idx, active_w in enumerate(ch):
            ev_start = active_w["start"]
            ev_end = ch[active_idx + 1]["start"] if active_idx + 1 < len(ch) else active_w["end"]
            ev_end = max(ev_start + 0.05, ev_end)
            parts: list[str] = []
            for j, w in enumerate(ch):
                tok = w["word"].upper() if uppercase else w["word"]
                tok = _escape_ass(tok)
                if j == active_idx:
                    parts.append(f"{{\\c{highlight}\\fscx112\\fscy112}}{tok}{{\\c{primary}\\fscx100\\fscy100}}")
                else:
                    parts.append(tok)
            line = " ".join(parts)
            events.append(
                f"Dialogue: 1,{_fmt_ass_time(ev_start)},{_fmt_ass_time(ev_end)},Default,,0,0,0,,{line}"
            )

    ass_path.write_text(ass_header + "\n".join(events) + "\n", encoding="utf-8")
    return srt_path, ass_path
