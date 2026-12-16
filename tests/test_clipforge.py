import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from clipforge import engine
from clipforge.styles import STYLES, get_style


def test_parse_ranges():
    assert engine.parse_ranges("01:22-02:10,04:31-05:42") == [(82, 130), (271, 342)]
    assert engine.parse_ranges("10-25.5") == [(10, 25.5)]


def test_baat_puri_end_extends_to_sentence():
    segs = [engine.Segment(0, 5, "Pehli baat shuru hui"),
            engine.Segment(5, 10, "aur yahan khatam hui."),
            engine.Segment(10, 15, "Doosri baat.")]
    start, end = engine.baat_puri_snap(1, 7, segs, duration=15)
    assert end >= 10.5  # sentence end + 0.5 tail


def test_baat_puri_start_not_mid_sentence():
    segs = [engine.Segment(0, 5, "Baat yahan se shuru"),
            engine.Segment(5, 10, "aur yahan khatam.")]
    start, end = engine.baat_puri_snap(6, 9, segs, duration=10)
    assert start == 0


def test_styles_70():
    assert len(STYLES) >= 70
    assert get_style("hormozi-yellow").name == "hormozi-yellow"
    assert get_style(1).name == STYLES[0].name


def test_srt_and_ass():
    segs = [engine.Segment(10, 16, "ye ek test jumla hai doston ke liye")]
    srt = engine.make_srt(segs, 10, 16)
    assert "00:00:00,000" in srt
    ass = engine.make_ass(segs, 10, 16, get_style("hormozi-yellow"))
    assert "Dialogue:" in ass and "PlayResX: 1080" in ass


def test_score_moments_picks_energy():
    energy = [0.01] * 60 + [0.9] * 20 + [0.01] * 60
    picks = engine.score_moments([], energy, clip_len=30, top=3, duration=140)
    assert picks and any(p["start"] < 80 and p["end"] > 60 for p in picks)


def test_seo_pack():
    pack = engine.seo_pack("Ottoman Empire", "Sultan ne kabhi haar nahi mani.",
                           lang="roman-urdu")
    assert "## Title" in pack and "romanurdu" in pack and "## Tags" in pack




def test_languages():
    from clipforge.languages import LANGUAGES, get_language
    assert len(LANGUAGES) >= 6
    for code in ("en", "roman-urdu", "hi", "ar", "es", "tr"):
        assert get_language(code)["code"] == code
    assert get_language("urdu")["code"] == "roman-urdu"


def test_seo_each_language():
    for code in ("en", "roman-urdu", "ar", "es"):
        pack = engine.seo_pack("Test", "Ye ek khaas baat hai.", lang=code)
        assert "## Title" in pack


def test_is_url():
    from clipforge.downloader import is_url
    assert is_url("https://www.youtube.com/watch?v=abc123")
    assert is_url("https://www.twitch.tv/videos/123456")
    assert is_url("http://vimeo.com/12345")
    assert not is_url("video.mp4")
    assert not is_url("./videos/podcast.mp4")
    assert not is_url("")
    assert not is_url(None)


def test_download_missing_ytdlp_message():
    # yt-dlp na ho to crash nahi, saaf install message
    from clipforge import downloader
    orig = downloader.find_ytdlp
    downloader.find_ytdlp = lambda: None
    try:
        downloader.download_url("https://www.youtube.com/watch?v=abc", "/tmp/x")
        raise AssertionError("DownloadError aana chahiye tha")
    except downloader.DownloadError as e:
        assert "pip install" in str(e) and "yt-dlp" in str(e)
    finally:
        downloader.find_ytdlp = orig


def test_find_moments():
    segs = [engine.Segment(0, 5, "Aaj hum elephants ki baat karenge."),
            engine.Segment(5, 10, "Ye bahut bare hote hain."),
            engine.Segment(30, 35, "Elephants ki soond lambi hoti hai.")]
    picks = engine.find_moments(segs, "elephants", duration=40)
    assert len(picks) == 2
    assert picks[0]["match_time"] == 0
    assert engine.find_moments(segs, "giraffe") == []


def test_transcript_list_and_vtt_clean(tmp_path=None):
    import tempfile, os as _os
    vtt = ("WEBVTT\nKind: captions\nLanguage: en\n\n"
           "00:00:01.000 --> 00:00:04.000\n"
           "hello<00:00:02.000><c> world</c>\n\n"
           "00:00:04.000 --> 00:00:06.000\nhello world\n\n"
           "00:00:06.000 --> 00:00:09.000\nhello world again doston\n")
    with tempfile.NamedTemporaryFile("w", suffix=".vtt", delete=False) as f:
        f.write(vtt)
        path = f.name
    segs = engine.load_transcript(path)
    _os.unlink(path)
    assert segs and "<" not in segs[0].text
    listing = engine.transcript_list(segs)
    assert "[00:01.00" in listing and "hello" in listing


def test_download_command_shape():
    from clipforge.downloader import build_command
    cmd = build_command(["yt-dlp"], "https://youtu.be/abc", "/tmp/out")
    assert "--no-playlist" in cmd
    assert cmd[-1] == "https://youtu.be/abc"
    assert any("height<=1080" in c for c in cmd)
if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("All tests passed.")
