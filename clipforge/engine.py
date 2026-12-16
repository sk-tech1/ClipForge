"""ClipForge core: exact ranges, complete-sentence snap, auto moments, SEO pack.

Zero API keys. Everything runs locally with ffmpeg + stdlib.
"""
from __future__ import annotations

import json
import math
import re
import subprocess
from dataclasses import dataclass, field

# ---------------------------------------------------------------- ranges

def parse_time(s: str) -> float:
    """'01:22', '1:02:03', '82', '82.5' -> seconds."""
    s = s.strip()
    if ":" not in s:
        return float(s)
    parts = [float(p) for p in s.split(":")]
    total = 0.0
    for p in parts:
        total = total * 60 + p
    return total


def parse_ranges(spec: str) -> list[tuple[float, float]]:
    """'01:22-02:10,04:31-05:42' -> [(82,130),(271,342)]"""
    out = []
    for chunk in spec.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        a, _, b = chunk.partition("-")
        start, end = parse_time(a), parse_time(b)
        if end <= start:
            raise ValueError(f"range end must be after start: {chunk}")
        out.append((start, end))
    if not out:
        raise ValueError("no ranges given")
    return out


def fmt_time(sec: float) -> str:
    m, s = divmod(max(0.0, sec), 60)
    return f"{int(m):02d}:{s:05.2f}"


# ---------------------------------------------------------------- transcript

@dataclass
class Word:
    start: float
    end: float
    text: str


@dataclass
class Segment:
    start: float
    end: float
    text: str
    words: list[Word] = field(default_factory=list)


SENTENCE_END = (".", "!", "?", "۔", "؟")


def load_transcript(path: str) -> list[Segment]:
    """Load .srt, .vtt or whisper-style .json transcript."""
    text = open(path, encoding="utf-8").read()
    if path.endswith(".json"):
        data = json.loads(text)
        segs = data.get("segments", data if isinstance(data, list) else [])
        out = []
        for s in segs:
            words = [Word(w["start"], w["end"], w["word"].strip())
                     for w in s.get("words", [])]
            out.append(Segment(s["start"], s["end"], s["text"].strip(), words))
        return out
    # SRT / VTT
    out = []
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n"))
    for block in blocks:
        m = re.search(
            r"(\d+:\d\d:\d\d[.,]\d+)\s*-->\s*(\d+:\d\d:\d\d[.,]\d+)", block)
        if not m:
            continue
        def ts(x):
            h, mi, rest = x.replace(",", ".").split(":")
            return int(h) * 3600 + int(mi) * 60 + float(rest)
        lines = [l for l in block.split("\n")
                 if "-->" not in l and not l.strip().isdigit()
                 and l.strip() and l.strip() != "WEBVTT"
                 and not l.strip().startswith(("Kind:", "Language:"))]
        # Strip inline tags from YouTube auto-captions: <00:00:01.000><c>word</c>
        text = " ".join(lines)
        text = re.sub(r"<[^>]+>", "", text)
        text = (text.replace("&nbsp;", " ").replace("&amp;", "&")
                .replace("&lt;", "<").replace("&gt;", ">")
                .replace("&#39;", "'").replace("&quot;", '"'))
        text = re.sub(r"\s+", " ", text).strip()
        if text:
            out.append(Segment(ts(m.group(1)), ts(m.group(2)), text))
    # Auto-captions roll: the same line repeats or grows.
    # Drop duplicates and lines already contained in the previous one.
    cleaned: list[Segment] = []
    for seg in out:
        if cleaned and seg.text == cleaned[-1].text:
            cleaned[-1].end = max(cleaned[-1].end, seg.end)
            continue
        if cleaned and seg.text.startswith(cleaned[-1].text + " "):
            # rolling: the new line is a grown version of the old one
            cleaned[-1] = Segment(cleaned[-1].start, seg.end, seg.text)
            continue
        cleaned.append(seg)
    return cleaned


def transcript_list(segments: list[Segment]) -> str:
    """Full transcript with timestamps, numbered — for picking a moment."""
    lines = []
    for i, seg in enumerate(segments, 1):
        lines.append(f"{i:>4}. [{fmt_time(seg.start)} - {fmt_time(seg.end)}] {seg.text}")
    return "\n".join(lines)


def _normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9\u0600-\u06ff ]", " ", text.lower())


def find_moments(segments: list[Segment], query: str, top: int = 5,
                 pad_before: float = 2.0, pad_after: float = 12.0,
                 duration: float | None = None) -> list[dict]:
    """Type a word or phrase, find it in the transcript, return that moment.

    A clip is built around every match (pad_before, pad_after); the
    complete-sentence snap finishes the sentence afterwards.
    """
    q = re.sub(r"\s+", " ", _normalize(query)).strip()
    if not q or not segments:
        return []
    picks = []
    # 1) Match inside a single segment
    matched_idx = set()
    for i, seg in enumerate(segments):
        if q in re.sub(r"\s+", " ", _normalize(seg.text)):
            matched_idx.add(i)
    # 2) Phrase split across segments: join and search
    if not matched_idx:
        joined = " ".join(_normalize(s.text) for s in segments)
        joined = re.sub(r"\s+", " ", joined)
        pos = joined.find(q)
        while pos != -1:
            # which segment is at this position
            acc = 0
            for i, seg in enumerate(segments):
                seg_norm = re.sub(r"\s+", " ", _normalize(seg.text)).strip()
                if acc + len(seg_norm) >= pos:
                    matched_idx.add(i)
                    break
                acc += len(seg_norm) + 1
            pos = joined.find(q, pos + len(q))
    for i in sorted(matched_idx):
        seg = segments[i]
        start = max(0.0, seg.start - pad_before)
        end = seg.end + pad_after
        if duration:
            end = min(end, duration)
        # Merge nearby matches into one clip
        if picks and start <= picks[-1]["end"]:
            picks[-1]["end"] = max(picks[-1]["end"], end)
            picks[-1]["text"] += " " + seg.text
            continue
        picks.append({"start": start, "end": end, "score": None,
                      "match_time": seg.start, "text": seg.text})
        if len(picks) >= top:
            break
    return picks


# ------------------------------------------------------- complete sentences

def baat_puri_snap(start: float, end: float, segments: list[Segment],
                   tail: float = 0.5, max_extend: float = 8.0,
                   duration: float | None = None) -> tuple[float, float]:
    """Snap a cut so the sentence is complete.

    Start moves back to the beginning of the sentence it lands in
    (never mid-sentence). End moves forward to the end of the sentence
    it lands in, plus a tail so the last word is not clipped.
    """
    if segments:
        # start: if inside a segment that is not a sentence start,
        # walk back to the previous sentence boundary.
        for i, seg in enumerate(segments):
            if seg.start < start < seg.end:
                j = i
                while j > 0 and not segments[j - 1].text.rstrip().endswith(SENTENCE_END):
                    j -= 1
                    if start - segments[j].start > max_extend:
                        break
                start = min(start, segments[j].start)
                break
        # end: extend to sentence end.
        for i, seg in enumerate(segments):
            if seg.start < end < seg.end or (i and segments[i-1].end <= end <= seg.start):
                j = i if seg.start < end < seg.end else i - 1
                while j < len(segments) - 1 and not segments[j].text.rstrip().endswith(SENTENCE_END):
                    if segments[j].end - end > max_extend:
                        break
                    j += 1
                end = max(end, segments[j].end)
                break
    end = end + tail
    if duration:
        end = min(end, duration)
    return max(0.0, start), end


# ---------------------------------------------------------------- auto moments

HOOK_WORDS = {
    "never", "nobody", "secret", "shocking", "truth", "mistake", "free",
    "kabhi", "koi", "raaz", "sach", "galti", "muft", "hairan", "kyun",
    "why", "how", "stop", "warning", "danger", "insane", "crazy",
}


def audio_energy(video: str, window: float = 1.0) -> list[float]:
    """RMS energy per second via ffmpeg astats. Empty if no audio."""
    cmd = ["ffmpeg", "-i", video, "-vn", "-af",
           f"astats=metadata=1:reset={int(44100*window)},"
           "ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-",
           "-f", "null", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except Exception:
        return []
    vals = []
    for line in r.stdout.splitlines():
        if "RMS_level=" in line:
            try:
                v = float(line.rsplit("=", 1)[1])
                vals.append(0.0 if math.isinf(v) else 10 ** (v / 20))
            except ValueError:
                pass
    return vals


def score_moments(segments: list[Segment], energy: list[float],
                  clip_len: float = 35.0, top: int = 5,
                  duration: float | None = None) -> list[dict]:
    """Rank candidate clips: audio energy + hook words + speech pace."""
    if duration is None:
        duration = max([s.end for s in segments] + [len(energy), clip_len])
    cands = []
    step = 5.0
    t = 0.0
    max_e = max(energy) if energy else 1.0
    while t + 10 <= duration:
        end = min(t + clip_len, duration)
        seg_text = " ".join(s.text for s in segments
                            if s.end > t and s.start < end)
        words = seg_text.lower().split()
        hook = sum(1 for w in words if w.strip(".,!?") in HOOK_WORDS)
        pace = len(words) / max(1.0, end - t)
        e_slice = energy[int(t):int(end)] or [0.0]
        e_score = (sum(e_slice) / len(e_slice)) / (max_e or 1.0)
        # energy spike inside window (gaming/stream moments)
        spike = (max(e_slice) / (max_e or 1.0)) if e_slice else 0
        score = e_score * 40 + spike * 25 + min(hook, 5) * 5 + min(pace, 3) * 5
        cands.append({"start": t, "end": end, "score": round(score, 1),
                      "hook_words": hook, "text": seg_text[:200]})
        t += step
    cands.sort(key=lambda c: -c["score"])
    picked = []
    for c in cands:
        if all(abs(c["start"] - p["start"]) > clip_len * 0.7 for p in picked):
            picked.append(c)
        if len(picked) >= top:
            break
    return sorted(picked, key=lambda c: c["start"])


# ---------------------------------------------------------------- captions

def segments_in_range(segments, start, end):
    return [s for s in segments if s.end > start and s.start < end]


def make_srt(segments, start, end, max_words=6):
    lines, n = [], 1
    for seg in segments_in_range(segments, start, end):
        words = seg.text.split()
        chunks = [words[i:i+max_words] for i in range(0, len(words), max_words)] or [[]]
        span = (seg.end - seg.start) / len(chunks)
        for i, chunk in enumerate(chunks):
            cs = max(seg.start + i * span, start) - start
            ce = min(seg.start + (i + 1) * span, end) - start
            def ts(x):
                x = max(0.0, x)
                h, rem = divmod(x, 3600); m, s = divmod(rem, 60)
                return f"{int(h):02d}:{int(m):02d}:{s:06.3f}".replace(".", ",")
            lines.append(f"{n}\n{ts(cs)} --> {ts(ce)}\n{' '.join(chunk)}\n")
            n += 1
    return "\n".join(lines)


ANIMATIONS = ("none", "word-pop", "karaoke", "fade", "slide-up",
              "bounce", "typewriter", "scale-punch")


def _anim_prefix(animation, style):
    """ASS override tags for one caption event."""
    y = {8: style.margin_v, 5: 960}.get(style.alignment,
                                        1920 - style.margin_v)
    if animation == "fade":
        return r"{\fad(180,120)}"
    if animation == "slide-up":
        return r"{\move(540,%d,540,%d,0,260)\fad(120,80)}" % (y + 90, y)
    if animation == "bounce":
        return (r"{\fscx55\fscy55\t(0,130,\fscx118\fscy118)"
                r"\t(130,240,\fscx100\fscy100)}")
    if animation == "scale-punch":
        return r"{\fscx145\fscy145\t(0,190,\fscx100\fscy100)}"
    return ""


def make_ass(segments, start, end, style, max_words=6, animation="none"):
    from .styles import CaptionStyle  # noqa
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{style.ass_style_line()}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    for seg in segments_in_range(segments, start, end):
        words = seg.text.split()
        chunks = [words[i:i+max_words] for i in range(0, len(words), max_words)] or [[]]
        span = (seg.end - seg.start) / len(chunks)
        for i, chunk in enumerate(chunks):
            cs = max(seg.start + i * span, start) - start
            ce = min(seg.start + (i + 1) * span, end) - start
            def ts(x):
                x = max(0.0, x)
                h, rem = divmod(x, 3600); m, sec = divmod(rem, 60)
                return f"{int(h)}:{int(m):02d}:{sec:05.2f}"
            disp = [w.upper() if style.uppercase else w for w in chunk]
            anim = (animation or "none").lower()
            if anim not in ANIMATIONS:
                raise ValueError(f"unknown caption animation '{animation}'. "
                                 f"Choose: {', '.join(ANIMATIONS)}")
            if anim == "karaoke" or (anim == "none" and style.karaoke):
                per = int(span * 100 / max(1, len(chunk)))
                text = "".join(f"{{\\kf{per}}}{w} " for w in disp).strip()
                events.append(f"Dialogue: 0,{ts(cs)},{ts(ce)},Caption,,0,0,0,,{text}")
            elif anim in ("word-pop", "typewriter") and chunk:
                per = span / len(chunk)
                for wi, w in enumerate(disp):
                    ws, we = cs + wi * per, cs + (wi + 1) * per
                    if anim == "typewriter":
                        text = " ".join(disp[:wi + 1])
                    else:
                        parts = []
                        for j, word in enumerate(disp):
                            if j == wi:
                                parts.append(
                                    "{\\fscx130\\fscy130\\1c%s}%s{\\r}"
                                    % (style.ass_colour(style.highlight), word))
                            else:
                                parts.append(word)
                        text = " ".join(parts)
                    events.append(
                        f"Dialogue: 0,{ts(ws)},{ts(we)},Caption,,0,0,0,,{text}")
            else:
                text = _anim_prefix(anim, style) + " ".join(disp)
                events.append(f"Dialogue: 0,{ts(cs)},{ts(ce)},Caption,,0,0,0,,{text}")
    return header + "\n".join(events) + "\n"


# ---------------------------------------------------------------- SEO pack

def seo_pack(topic: str, clip_text: str, lang: str = "en") -> str:
    from .languages import get_language
    info = get_language(lang)
    clean = re.sub(r"\s+", " ", clip_text).strip()
    hook = clean.split(".")[0][:80] if clean else topic
    title = (hook if len(hook) >= 20 else f"{topic}: {hook}")[:70]
    tags = [topic.lower().replace(" ", "")] + info["tags"]
    tag_block = ", ".join(dict.fromkeys(tags))
    hashtags = " ".join(f"#{t}" for t in list(dict.fromkeys(tags))[:5])
    return f"""# SEO Pack — {topic}

## Title
{title}

## Description
{hook}. {clean[:200]}
The best moment from the full video — complete sentence, never cut short.
{hashtags}

## Hashtags
{hashtags}

## Tags (one block, copy-paste)
{tag_block}

## First comment (debate)
{info["comment"]}
"""
