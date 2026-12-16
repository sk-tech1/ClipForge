"""ClipForge CLI — one command, zero keys, plenty of options.

  clipforge video.mp4 --ranges 01:22-02:10,04:31-05:42
  clipforge video.mp4 --auto --top 5 --lang roman-urdu
  clipforge video.mp4 --gaming --caption-style mrbeast-bold
  clipforge https://www.youtube.com/watch?v=... --ranges 01:22-02:10
  clipforge --url https://www.twitch.tv/videos/... --auto
  clipforge --batch ./videos --auto
  clipforge --list-styles / --list-languages
"""
from __future__ import annotations

import argparse
import dataclasses
import glob
import json
import os
import subprocess
import sys

from . import downloader, engine
from .languages import get_language, list_languages
from .styles import get_style, list_styles

VIDEO_EXTS = (".mp4", ".mkv", ".mov", ".webm", ".avi")


def probe_duration(path: str) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "json", path], capture_output=True, text=True)
    return float(json.loads(r.stdout)["format"]["duration"])


def load_config(path: str | None) -> dict:
    """clipforge.toml / .json config — set defaults once, not flags every time."""
    candidates = [path] if path else ["clipforge.toml", "clipforge.json"]
    for c in candidates:
        if c and os.path.exists(c):
            if c.endswith(".json"):
                return json.load(open(c, encoding="utf-8"))
            try:
                import tomllib
                return tomllib.load(open(c, "rb"))
            except Exception:
                return {}
    return {}


def apply_style_options(style, args):
    changes = {}
    if args.caption_position:
        changes["alignment"] = {"bottom": 2, "middle": 5, "top": 8}[args.caption_position]
        changes["margin_v"] = {"bottom": 320, "middle": 60, "top": 120}[args.caption_position]
    if args.caption_size:
        changes["size"] = args.caption_size
    if args.caption_color:
        changes["primary"] = args.caption_color.lstrip("#").upper()
    if args.highlight_color:
        changes["highlight"] = args.highlight_color.lstrip("#").upper()
    if args.karaoke or args.word_highlight:
        changes["karaoke"] = True
    if args.caption_box:
        changes["box"] = args.caption_box.lstrip("#").upper()
    return dataclasses.replace(style, **changes) if changes else style


def cut_clip(video, start, end, out_path, ass_path=None, layout="crop",
             background="blur", bg_color="000000", speed=1.0,
             normalize=False, silence_cut=False, hook_text="",
             logo=None, logo_position="top-right"):
    dur = (end - start) / speed
    if layout == "split":
        vf = ("split[a][b];"
              "[a]crop=iw:ih*0.35:0:0,scale=1080:640[face];"
              "[b]scale=1080:1280:force_original_aspect_ratio=increase,"
              "crop=1080:1280[game];[face][game]vstack=inputs=2")
    elif layout == "blur" or background == "blur" and layout == "fit":
        vf = ("split[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,"
              "crop=1080:1920,boxblur=20[bg];"
              "[b]scale=1080:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2")
    elif layout == "fit":  # full frame on a coloured background
        vf = (f"scale=1080:1920:force_original_aspect_ratio=decrease,"
              f"pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=0x{bg_color}")
    else:  # crop centre 9:16 full screen
        vf = ("scale=1080:1920:force_original_aspect_ratio=increase,"
              "crop=1080:1920")
    if speed != 1.0:
        vf += f",setpts=PTS/{speed}"
    if hook_text:
        safe = hook_text.replace("'", "").replace(":", " -")[:60]
        vf += (f",drawtext=text='{safe}':fontsize=64:fontcolor=white:"
               "borderw=4:bordercolor=black:x=(w-text_w)/2:y=140:"
               "enable='lt(t,3)'")
    if ass_path:
        vf += f",subtitles={ass_path}"

    af = []
    if speed != 1.0:
        af.append(f"atempo={speed}")
    if normalize:
        af.append("loudnorm=I=-16:TP=-1.5:LRA=11")

    cmd = ["ffmpeg", "-y", "-ss", str(start), "-i", video]
    if logo:
        cmd += ["-i", logo]
        pos = {"top-right": "W-w-30:30", "top-left": "30:30",
               "bottom-right": "W-w-30:H-h-30",
               "bottom-left": "30:H-h-30"}[logo_position]
        vf_full = f"[0:v]{vf}[base];[1:v]scale=180:-1[logo];[base][logo]overlay={pos}[v]"
        cmd += ["-filter_complex", vf_full, "-map", "[v]", "-map", "0:a?"]
    else:
        cmd += ["-vf", vf]
    cmd += ["-t", str(dur)]
    if af:
        cmd += ["-af", ",".join(af)]
    cmd += ["-c:v", "libx264", "-preset", "fast", "-crf", "20",
            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out_path]
    target = out_path + ".tmp.mp4" if silence_cut else out_path
    cmd[-1] = target
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg failed:\n{r.stderr[-1500:]}")
    if silence_cut:
        _remove_silence(target, out_path)
        os.remove(target)


def _remove_silence(src, dst):
    """Cut out the silent parts and join the rest (video and audio)."""
    import re as _re
    r = subprocess.run(["ffmpeg", "-i", src, "-af",
                        "silencedetect=noise=-45dB:d=0.4", "-f", "null", "-"],
                       capture_output=True, text=True)
    starts = [float(x) for x in _re.findall(r"silence_start: ([0-9.]+)", r.stderr)]
    ends = [float(x) for x in _re.findall(r"silence_end: ([0-9.]+)", r.stderr)]
    total = probe_duration(src)
    keep, prev = [], 0.0
    for st, en in zip(starts, ends + [total] * (len(starts) - len(ends))):
        if st > prev + 0.1:
            keep.append((prev, st))
        prev = max(prev, en)
    if prev < total - 0.1:
        keep.append((prev, total))
    if not keep or (len(keep) == 1 and keep[0][0] == 0 and keep[0][1] >= total - 0.1):
        os.replace(src, dst) if False else subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", src, "-c", "copy", dst],
            check=True)
        return
    parts, fc = [], []
    for i, (a, b) in enumerate(keep):
        fc.append(f"[0:v]trim={a}:{b},setpts=PTS-STARTPTS[v{i}];"
                  f"[0:a]atrim={a}:{b},asetpts=PTS-STARTPTS[a{i}]")
        parts.append(f"[v{i}][a{i}]")
    fc.append("".join(parts) + f"concat=n={len(keep)}:v=1:a=1[v][a]")
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src,
                        "-filter_complex", ";".join(fc),
                        "-map", "[v]", "-map", "[a]",
                        "-c:v", "libx264", "-preset", "fast", "-crf", "20",
                        "-c:a", "aac", dst], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"silence cut failed:\n{r.stderr[-1000:]}")


def show_transcript(segments, out_root):
    """Show the full transcript with timestamps and save it to a file."""
    os.makedirs(out_root, exist_ok=True)
    text = engine.transcript_list(segments)
    open(os.path.join(out_root, "transcript.txt"), "w",
         encoding="utf-8").write(text + "\n")
    if segments:
        open(os.path.join(out_root, "transcript.srt"), "w",
             encoding="utf-8").write(engine.make_srt(
                 segments, 0, segments[-1].end + 1, max_words=12))
    print(f"\n--- Full transcript ({len(segments)} captions) ---")
    print(text)
    print(f"--- Transcript saved: {out_root}/transcript.txt ---")
    return text


def make_preview(video, start, end, segments, style, args, out_path):
    """Preview frame: a frame from the moment with captions burned in.

    Shows how the captions will look in the clip while you pick a moment.
    """
    # Grab a frame where a caption is on screen so the preview shows it
    in_range = engine.segments_in_range(segments, start, end) if segments else []
    offset = (max(0.2, in_range[0].start - start + 0.4) if in_range
              else min(2.0, max(0.5, (end - start) / 3)))
    vf = ("scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920")
    tmp_ass = None
    if segments:
        tmp_ass = out_path + ".ass"
        open(tmp_ass, "w", encoding="utf-8").write(
            engine.make_ass(segments, start, end, style,
                            max_words=args.words_per_line,
                            animation=getattr(args, "caption_animation",
                                              "none")))
        vf += f",subtitles={os.path.abspath(tmp_ass)}"
    r = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-ss", str(start), "-i", video,
         "-ss", str(offset), "-frames:v", "1", "-vf", vf, out_path],
        capture_output=True, text=True)
    if tmp_ass and os.path.exists(tmp_ass):
        os.remove(tmp_ass)
    return out_path if r.returncode == 0 and os.path.exists(out_path) else None


def process_video(video, args, out_root):
    duration = probe_duration(video)
    segments = engine.load_transcript(args.transcript) if args.transcript else []
    style = apply_style_options(get_style(args.caption_style), args)
    layout = "split" if args.gaming and args.layout == "crop" else args.layout
    topic = args.topic or os.path.splitext(os.path.basename(video))[0]

    if getattr(args, "show_transcript", False):
        if not segments:
            print("No transcript found. If the link has no captions, "
                  "pass --transcript file.srt.", file=sys.stderr)
            return []
        show_transcript(segments, out_root)
        if not (args.ranges or args.auto or args.gaming
                or getattr(args, "find", "") or getattr(args, "pick", False)):
            return []  # transcript only, no clip requested

    if getattr(args, "find", ""):
        if not segments:
            print("--find needs a transcript. Paste a link (captions are "
                  "fetched automatically) or pass --transcript file.srt.",
                  file=sys.stderr)
            return []
        picks = engine.find_moments(segments, args.find, top=args.top,
                                    duration=duration)
        if not picks:
            print(f'"{args.find}" was not found in the transcript. '
                  "Use --show-transcript to see all captions.", file=sys.stderr)
            return []
        print(f'Found {len(picks)} moment(s) for "{args.find}":')
        for pk in picks:
            print(f"  [{engine.fmt_time(pk['match_time'])}] {pk['text']}")
    elif getattr(args, "pick", False):
        if not segments:
            print("--pick needs a transcript.", file=sys.stderr)
            return []
        show_transcript(segments, out_root)
        raw = input("\nWhich numbered moment should become a clip? "
                    "(e.g. 3 or 3,7,12): ").strip()
        picks = []
        for tok in raw.replace(" ", ",").split(","):
            if tok.strip().isdigit():
                idx = int(tok.strip()) - 1
                if 0 <= idx < len(segments):
                    seg = segments[idx]
                    picks.append({"start": max(0.0, seg.start - 2),
                                  "end": min(duration, seg.end + 12),
                                  "score": None, "text": seg.text})
        if not picks:
            print("No valid number given.", file=sys.stderr)
            return []
    elif args.ranges:
        picks = [{"start": s, "end": e, "score": None}
                 for s, e in engine.parse_ranges(args.ranges)]
    elif args.auto or args.gaming:
        print("Measuring audio energy...")
        energy = engine.audio_energy(video)
        picks = engine.score_moments(segments, energy, clip_len=args.clip_len,
                                     top=args.top, duration=duration)
        if not picks:
            print("No moments found.", file=sys.stderr)
            return []
    else:
        raise SystemExit('Use --ranges, --auto, --find "word", --pick or '
                         "--show-transcript")

    os.makedirs(out_root, exist_ok=True)
    manifest = []
    for i, pick in enumerate(picks, 1):
        start, end = pick["start"], pick["end"]
        if not args.no_baat_puri:
            start, end = engine.baat_puri_snap(start, end, segments,
                                               duration=duration)
        clip_dir = os.path.join(out_root, f"clip-{i:02d}")
        os.makedirs(clip_dir, exist_ok=True)
        ass_path = None
        clip_text = " ".join(s.text for s in
                             engine.segments_in_range(segments, start, end))
        if segments:
            ass_path = os.path.join(clip_dir, "captions.ass")
            open(ass_path, "w", encoding="utf-8").write(
                engine.make_ass(segments, start, end, style,
                                max_words=args.words_per_line,
                                animation=getattr(args, "caption_animation",
                                                  "none")))
            open(os.path.join(clip_dir, "captions.srt"), "w",
                 encoding="utf-8").write(
                     engine.make_srt(segments, start, end,
                                     max_words=args.words_per_line))
        out_mp4 = os.path.join(clip_dir, "clip.mp4")
        print(f"Clip {i}: {engine.fmt_time(start)} -> {engine.fmt_time(end)}"
              + (f"  score {pick['score']}" if pick.get("score") else ""))
        if clip_text:
            print(f"  Captions: {clip_text[:160]}")
        if getattr(args, "preview", False):
            prev = make_preview(video, start, end, segments, style, args,
                                os.path.join(clip_dir, "preview.jpg"))
            if prev:
                print(f"  Preview (with captions): {prev}")
        cut_clip(video, start, end, out_mp4,
                 ass_path=os.path.abspath(ass_path) if ass_path else None,
                 layout=layout, background=args.background,
                 bg_color=args.bg_color.lstrip("#"), speed=args.speed,
                 normalize=args.normalize, silence_cut=args.silence_cut,
                 hook_text=args.hook_text, logo=args.logo,
                 logo_position=args.logo_position)
        open(os.path.join(clip_dir, "seo-pack.md"), "w",
             encoding="utf-8").write(engine.seo_pack(topic, clip_text,
                                                     args.lang))
        manifest.append({"clip": i, "start": start, "end": end,
                         "score": pick.get("score"), "file": out_mp4,
                         "lang": args.lang, "style": style.name,
                         "animation": getattr(args, "caption_animation", "none"),
                         "text": clip_text[:300]})
    open(os.path.join(out_root, "manifest.json"), "w",
         encoding="utf-8").write(json.dumps(manifest, indent=2,
                                            ensure_ascii=False))
    return manifest


def build_parser():
    p = argparse.ArgumentParser(
        prog="clipforge",
        description="Turn long videos into viral Shorts. Zero keys, zero "
                    "watermark, complete-sentence cuts.")
    p.add_argument("video", nargs="?",
                   help="source video file or link (YouTube/Twitch/Vimeo)")
    p.add_argument("--url", help="video link: YouTube/Twitch/Vimeo etc. "
                                  "(downloaded with yt-dlp)")
    p.add_argument("--max-height", type=int, default=1080,
                   help="maximum link download quality (default 1080)")
    p.add_argument("--ranges", help="exact timestamps: 01:22-02:10,04:31-05:42")
    p.add_argument("--find", default="",
                   help='type a word or phrase to find that moment in the '
                        'transcript and clip it: --find "elephants"')
    p.add_argument("--pick", action="store_true",
                   help="show the numbered transcript and type a number "
                        "to select a moment")
    p.add_argument("--show-transcript", action="store_true",
                   help="list the full transcript with timestamps")
    p.add_argument("--preview", action="store_true",
                   help="create a preview frame with captions for every clip")
    p.add_argument("--web", action="store_true",
                   help="open the WebUI: a professional screen in your browser")
    p.add_argument("--port", type=int, default=7861)
    p.add_argument("--auto", action="store_true")
    p.add_argument("--gaming", action="store_true",
                   help="gaming/stream: energy spikes + split layout")
    p.add_argument("--batch", help="folder: process all videos at once")
    p.add_argument("--top", type=int, default=5)
    p.add_argument("--clip-len", type=float, default=35.0)
    p.add_argument("--transcript", help=".srt/.vtt/.json")
    p.add_argument("--lang", default="en",
                   help="en/roman-urdu/ur/hi/ar/es/tr/pt")
    p.add_argument("--list-languages", action="store_true")
    p.add_argument("--caption-style", default="hormozi-yellow")
    p.add_argument("--caption-animation", default="none",
                   choices=["none", "word-pop", "karaoke", "fade",
                            "slide-up", "bounce", "typewriter",
                            "scale-punch"],
                   help="caption animation")
    p.add_argument("--list-styles", action="store_true")
    p.add_argument("--caption-position", choices=["bottom", "middle", "top"])
    p.add_argument("--caption-size", type=int)
    p.add_argument("--caption-color", help="RRGGBB")
    p.add_argument("--highlight-color", help="RRGGBB")
    p.add_argument("--caption-box", help="background box colour RRGGBB")
    p.add_argument("--word-highlight", action="store_true",
                   help="word-by-word highlight")
    p.add_argument("--karaoke", action="store_true")
    p.add_argument("--words-per-line", type=int, default=6)
    p.add_argument("--layout", choices=["crop", "blur", "split", "fit"],
                   default="crop")
    p.add_argument("--background", choices=["blur", "color"], default="blur")
    p.add_argument("--bg-color", default="000000")
    p.add_argument("--speed", type=float, default=1.0)
    p.add_argument("--normalize", action="store_true",
                   help="volume normalize (loudnorm)")
    p.add_argument("--silence-cut", action="store_true",
                   help="cut out silence")
    p.add_argument("--hook-text", default="",
                   help="big hook text for the first 3 seconds")
    p.add_argument("--logo", help="your logo/watermark PNG")
    p.add_argument("--logo-position",
                   choices=["top-right", "top-left", "bottom-right",
                            "bottom-left"], default="top-right")
    p.add_argument("--no-baat-puri", action="store_true",
                   help="do not snap cuts to complete sentences")
    p.add_argument("--topic", default="")
    p.add_argument("--config", help="clipforge.toml/json defaults")
    p.add_argument("--out", default="clipforge-out")
    return p


def main(argv=None):
    p = build_parser()
    args = p.parse_args(argv)
    # config defaults (flags win)
    cfg = load_config(args.config)
    for k, v in cfg.items():
        key = k.replace("-", "_")
        if hasattr(args, key) and getattr(args, key) in (None, "", False, 5, 35.0, 1.0, 6, "en", "hormozi-yellow", "crop", "blur", "000000", "top-right", "clipforge-out"):
            setattr(args, key, v)
    if args.list_styles:
        print(list_styles()); return 0
    if args.list_languages:
        print(list_languages()); return 0
    get_language(args.lang)  # validate
    if getattr(args, "web", False):
        from .web import serve
        serve(port=args.port)
        return 0

    if args.batch:
        videos = sorted(f for f in glob.glob(os.path.join(args.batch, "*"))
                        if f.lower().endswith(VIDEO_EXTS))
        if not videos:
            print(f"No videos in batch folder: {args.batch}", file=sys.stderr)
            return 1
        total = 0
        for v in videos:
            name = os.path.splitext(os.path.basename(v))[0]
            print(f"\n=== {name} ===")
            total += len(process_video(v, args, os.path.join(args.out, name)))
        print(f"\nBatch done: {len(videos)} videos, {total} clips -> {args.out}/")
        return 0

    # Link option: --url flag or a link as the main argument
    url = args.url or (args.video if downloader.is_url(args.video) else None)
    if url:
        try:
            args.video = downloader.download_url(
                url, os.path.join(args.out, "_source"),
                max_height=args.max_height)
        except downloader.DownloadError as e:
            print(str(e), file=sys.stderr)
            return 2
        # Fetch the link captions too so transcript/find/preview work
        if not args.transcript:
            sub = downloader.download_subtitles(
                url, os.path.join(args.out, "_source"), lang=args.lang)
            if sub:
                args.transcript = sub
                if not (args.ranges or args.auto or args.gaming
                        or args.find or args.pick):
                    args.show_transcript = True
    if not args.video:
        p.error("give a video file or link, or --batch folder, or --list-styles")
    if not os.path.exists(args.video):
        print(f"File not found: {args.video}", file=sys.stderr)
        return 1
    manifest = process_video(args.video, args, args.out)
    print(f"\nDone: {len(manifest)} clip(s) -> {args.out}/")
    print("No watermark, no credits, no expiry.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
