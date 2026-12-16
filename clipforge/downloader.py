"""Download a video from a link — YouTube / Twitch / Vimeo and more.

yt-dlp is optional: with it, links just work; without it, you get a clear
message and install instructions, never a crash.

  clipforge https://www.youtube.com/watch?v=... --ranges 01:22-02:10
  clipforge --url https://www.twitch.tv/videos/... --auto
"""
from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import sys

_URL_RE = re.compile(r"^https?://[^\s/$.?#].[^\s]*$", re.IGNORECASE)

INSTALL_HINT = (
    "Link downloads need yt-dlp, which is not installed yet.\n"
    "Install it once:\n"
    '  pip install "clipforge[url]"\n'
    "or directly:\n"
    "  pip install yt-dlp\n"
    "Then run the same command again. Clipping from a file works without it."
)


class DownloadError(RuntimeError):
    """Download failed — the message is safe to show the user."""


def is_url(value: str | None) -> bool:
    """Is the argument a link or a file path? Detect http/https links."""
    return bool(value) and bool(_URL_RE.match(value.strip()))


def find_ytdlp() -> list[str] | None:
    """Find the yt-dlp command: binary on PATH, else the python module."""
    exe = shutil.which("yt-dlp")
    if exe:
        return [exe]
    if importlib.util.find_spec("yt_dlp") is not None:
        return [sys.executable, "-m", "yt_dlp"]
    return None


def build_command(ytdlp: list[str], url: str, out_dir: str,
                  max_height: int = 1080) -> list[str]:
    """yt-dlp command: single video (no playlist), mp4 merge, up to 1080p."""
    template = os.path.join(out_dir, "%(title).80s-%(id)s.%(ext)s")
    fmt = (f"bestvideo[height<={max_height}]+bestaudio/"
           f"best[height<={max_height}]/best")
    return ytdlp + [
        "--no-playlist",
        "--no-warnings",
        "-f", fmt,
        "--merge-output-format", "mp4",
        "--restrict-filenames",
        "-o", template,
        "--print", "after_move:filepath",
        url,
    ]


def download_url(url: str, out_dir: str, max_height: int = 1080) -> str:
    """Download a link and return the local file path.

    Raises DownloadError with a clear message if yt-dlp is missing or the
    download fails.
    """
    if not is_url(url):
        raise DownloadError(f"That does not look like a link: {url}")
    ytdlp = find_ytdlp()
    if ytdlp is None:
        raise DownloadError(INSTALL_HINT)
    os.makedirs(out_dir, exist_ok=True)
    print(f"Downloading link: {url}")
    r = subprocess.run(build_command(ytdlp, url, out_dir, max_height),
                       capture_output=True, text=True)
    if r.returncode != 0:
        tail = (r.stderr or r.stdout or "").strip().splitlines()
        reason = tail[-1] if tail else "unknown error"
        raise DownloadError(
            f"Download failed: {reason}\n"
            "Check the link (private or age-restricted videos cannot be "
            "downloaded), or download the file yourself and pass its path.")
    # --print after_move:filepath puts the real path on the last line
    lines = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
    for line in reversed(lines):
        if os.path.exists(line):
            print(f"Downloaded: {line}")
            return line
    # Fallback: newest video file in out_dir
    vids = [os.path.join(out_dir, f) for f in os.listdir(out_dir)
            if f.lower().endswith((".mp4", ".mkv", ".webm", ".mov"))]
    if vids:
        newest = max(vids, key=os.path.getmtime)
        print(f"Downloaded: {newest}")
        return newest
    raise DownloadError("Download finished but the file was not found. Try again.")


# ClipForge language -> subtitle language codes (own language first, then English)
SUB_LANGS = {
    "en": "en.*,en",
    "roman-urdu": "ur.*,ur,en.*,en",
    "ur": "ur.*,ur,en.*,en",
    "hi": "hi.*,hi,en.*,en",
    "ar": "ar.*,ar,en.*,en",
    "es": "es.*,es,en.*,en",
    "tr": "tr.*,tr,en.*,en",
    "pt": "pt.*,pt,en.*,en",
}


def download_subtitles(url: str, out_dir: str, lang: str = "en") -> str | None:
    """Fetch captions/transcript for a link (manual or auto). None if missing.

    Never crashes — without captions the clip is made without them, or the
    user can pass their own .srt.
    """
    ytdlp = find_ytdlp()
    if ytdlp is None or not is_url(url):
        return None
    os.makedirs(out_dir, exist_ok=True)
    before = set(os.listdir(out_dir))
    template = os.path.join(out_dir, "%(title).80s-%(id)s.%(ext)s")
    cmd = ytdlp + [
        "--no-playlist", "--no-warnings", "--skip-download",
        "--write-subs", "--write-auto-subs",
        "--sub-langs", SUB_LANGS.get(lang, "en.*,en"),
        "--sub-format", "vtt/srt/best",
        "--restrict-filenames",
        "-o", template,
        url,
    ]
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    except Exception:
        return None
    subs = [os.path.join(out_dir, f) for f in os.listdir(out_dir)
            if f.lower().endswith((".vtt", ".srt"))]
    if not subs:
        return None
    # New file first, otherwise the newest
    new = [s for s in subs if os.path.basename(s) not in before]
    pick = max(new or subs, key=os.path.getmtime)
    print(f"Captions found: {pick}")
    return pick
