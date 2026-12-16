# ClipForge 🔥

**Viral Shorts from long videos — exact timestamps, complete-sentence cuts, Roman Urdu captions, SEO pack. Zero API keys. Zero watermark. Zero credits.**

OpusClip eats credits, deletes your clips after 3 days, and cuts clips mid-sentence. ClipForge runs on your own computer — your video is never uploaded, clips are unlimited, and they stay yours forever.

## Demo

![ClipForge demo](examples/demo.svg)

Paste a link, pick the exact moment, get auto-captions in 8 languages
(including Roman Urdu), choose from 80 caption styles, export in Shorts,
long or square format — with a full SEO pack for every clip.

## Auto-captions (Android app)

Video has no captions? Tap **✨ Auto-generate captions** in the app: it
listens to the audio on the phone with an offline Vosk speech model
and writes timed captions itself. The English and Hindi (Roman Urdu)
models are bundled inside the APK, so there is no model download to
fail; other languages download their model once (about 40 MB).
YouTube streams come from the VISIONOS / IOS_PRODUCER clients, whose
URLs do not need a PO token (IOS/ANDROID/ANDROID_VR URLs now return
HTTP 403 without one, and the public Piped/Invidious instances are
dead — both verified by testing, Dec 2026).
Works for English, Hindi, Spanish, Turkish, Portuguese and Roman Urdu
(Hindi model + Roman transliteration). No small offline model exists
for Urdu script or Arabic yet, so those ask you to pick Roman Urdu or
English instead of producing junk. Audio never leaves the phone.

## 3-step quickstart

```bash
pip install clipforge        # or: git clone + pip install .
clipforge video.mp4 --ranges 01:22-02:10,04:31-05:42
clipforge video.mp4 --auto --top 5
```

That's it. Every clip comes with `clip.mp4` (1080×1920), `captions.srt`, and a full `seo-pack.md`.

## WebUI — professional screen

```bash
pip install "clipforge[url]"
clipforge --web        # http://127.0.0.1:7861
```

A dark, professional screen: paste a link or choose a file, **all captions
list with timestamps**, **type a word to find the moment** or click a
transcript line, **preview the captions on the video**, pick a style and
language, create the clip, download it. The whole UI is in English.

## Clip straight from a link

```bash
pip install "clipforge[url]"   # yt-dlp, one time
clipforge https://www.youtube.com/watch?v=... --find "elephants"
clipforge --url https://www.twitch.tv/videos/... --auto
clipforge https://www.youtube.com/watch?v=... --show-transcript
```

Paste a link and the **captions come with the video** — the full transcript
lists with timestamps. Then pick the moment three ways:

- `--find "word"` — type a word or phrase, clip that exact moment
- `--pick` — numbered transcript, type a number to select
- `--ranges 01:22-02:10` — exact timestamps

Add `--preview` and every clip gets a preview frame with captions burned
in, so you see how the captions look while choosing the moment.
If yt-dlp is missing the tool never crashes — it tells you how to install it.

## The features people ask for and never get

| Feature | OpusClip / Klap | OpenShorts | **ClipForge** |
|---|---|---|---|
| Price | $15–29/month, credits expire | Free, but Docker + 8GB RAM + Gemini key | **Free, one command, no key** |
| Watermark / expiry | Watermark on free, clips gone in 3 days | No | **Never** |
| Exact timestamps yourself | Feature request, still missing | No | **✅ `--ranges 01:22-02:10,...`** |
| Paste link, captions included | Upload + credits | Docker setup | **✅ YouTube/Twitch/Vimeo link, transcript list** |
| Type a word to find a moment | No | No | **✅ `--find "word"` + caption preview** |
| WebUI | Cloud screen, paid | Docker screen | **✅ `clipforge --web`, local dark UI** |
| Complete-sentence cuts | Cuts mid-sentence | No | **✅ Sentence complete + 0.5s tail** |
| Roman Urdu / Hinglish captions | Turns Urdu into Hindi | No | **✅ Language pin `--lang roman-urdu`** |
| Gaming / stream mode | Podcast only | Face tracking | **✅ Energy spikes + facecam split** |
| Caption styles | Limited | Limited | **80 styles** (`--list-styles`) |
| SEO pack with every clip | No | No | **✅ Title, description, hashtags, tags, first comment** |
| SRT / project export | Lock-in, paid | Some | **✅ Always free** |
| Video upload | Goes to the cloud | Local (Docker) | **Local, never uploaded** |

## Modes

### 1. Exact ranges — you know the moment
```bash
clipforge podcast.mp4 --ranges 01:22-02:10,04:31-05:42 --transcript podcast.srt
```
Give a transcript and the **complete-sentence snap** applies automatically: the clip never starts mid-sentence, and the last word gets a 0.5 second tail before the cut. Turn it off with `--no-baat-puri`.

### 2. Auto moments — the tool finds them
```bash
clipforge stream.mp4 --auto --top 5 --transcript stream.srt
```
Best moments are scored by audio energy + hook words + speech pace. No LLM key needed.

### 3. Gaming mode
```bash
clipforge gameplay.mp4 --gaming --top 3
```
Audio energy spikes find the big moments, with a facecam-on-top + gameplay-below split layout.

## Caption styles
```bash
clipforge --list-styles
clipforge video.mp4 --ranges 00:10-00:45 --caption-style mrbeast-bold
```
Hormozi yellow, MrBeast bold, karaoke highlight, neon, typewriter… **80 styles** in total, pick by name or number.

## Layouts
- `--layout crop` (default) — full-screen 9:16, no blur bars
- `--layout blur` — full frame over a blurred background
- `--layout split` — facecam + gameplay

## Requirements
- Python 3.10+, ffmpeg
- No API key, no account, no Docker

## The honest part
Moment selection is heuristic — it does not understand like Gemini/OpusClip. But exact ranges + complete-sentence cuts + Roman Urdu + zero keys + SEO pack is a combination no clipping tool in the world has. No scheduler/dubbing yet.

## License
MIT — free, and it stays free.

## Languages (8)
`--lang en | roman-urdu | ur | hi | ar | es | tr | pt` — captions, hook words and the SEO pack in that language. `--list-languages` shows the full list.

## All options
```bash
clipforge video.mp4 --ranges 01:22-02:10 \
  --lang roman-urdu --caption-style hormozi-yellow \
  --caption-position bottom --caption-size 72 \
  --caption-color FFD400 --highlight-color FFFFFF \
  --word-highlight --karaoke --words-per-line 5 \
  --layout crop --background blur --bg-color 000000 \
  --speed 1.1 --normalize --silence-cut \
  --hook-text "LISTEN TO THIS SECRET" --logo logo.png --logo-position top-right
clipforge --batch ./videos --auto --top 3
```
- Layouts: `crop` (full-screen), `blur`, `split` (facecam+gameplay), `fit` (colour background)
- Config file: write defaults in `clipforge.toml` so you never retype flags

## Android app (APK) — v0.9.0

A lightweight WebView app with the same English UI: paste a video link or
choose a video file, tap a transcript line or type a word to find the
moment, drag the timeline handles to select exactly the part you want
(the preview plays only that part), pick a format — **Shorts 9:16**
(default), **Long 16:9** or **Square 1:1** — and export the clip to
Downloads/ClipForge. The whole video always fits inside the chosen
format (blurred fill behind it), so nothing is cut off. Changing the
caption language translates the caption lines themselves (timings kept,
all 8 languages, Roman Urdu included) and the SEO pack follows — not
only the SEO templates. A downloaded YouTube/Vimeo segment is only the
selected seconds long; the app keeps its local timing separate from the
original video time, so a moment picked at 2:00 still clips correctly.

More in the app:

- **80 caption styles as visual preview cards** — see your own caption
  line in each style before you pick, no guessing from names
- **Caption editor in the app** — edit text and times, add/delete lines,
  paste a transcript, download the .srt; edits survive reloads
- **Auto-captions for the selected part only** — minutes of work become
  seconds; captions and audio are cached, so nothing is made twice;
  runs in the background with a progress notification
- **Quality picker** — 360p / 480p / 720p (default) / 1080p for both
  download and clip; lower quality = faster download
- **Language tap = instant change** — captions + SEO switch in place,
  cached per language
- **SEO pack section with Copy buttons** — title, description, hashtags,
  tags (one comma block), first comment; ready before and after the clip
- **Minute:second time input** — type `1:30` or plain `90`

### Build the APK yourself

```bash
bash android/build-apk.sh   # needs JDK 17+ + Android SDK build-tools 34
```

The script downloads the two bundled Vosk speech models once
(English + Hindi/Roman Urdu, ~82 MB, from alphacephei.com) and stages
them into the APK, so auto-captions work offline from the first tap.
App name **ClipForge**, scissors + play icon, splash screen, min Android 8.

> Note: binary files (the built APK, Vosk `.so`/`.jar` libraries and
> screenshot images) are not stored in this repository. The build script
> fetches the speech models itself; the Vosk/JNA libraries live in
> `android/libs/` and `android/jniLibs/` in the full source tree
> (see `android/NOTICE.md` for their licences).
