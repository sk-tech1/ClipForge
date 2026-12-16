"""ClipForge WebUI — professional dark screen, one file, stdlib only.

  clipforge --web            # http://127.0.0.1:7861

Paste a link or choose a file. The transcript appears with timestamps;
type a word to find a moment or click a transcript line, preview the
captions on the video, pick a style and language, create the clip and
download it.
"""
from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

from . import downloader, engine
from .languages import LANGUAGES
from .styles import STYLES

WORK = os.path.abspath("clipforge-web-out")
JOBS: dict[str, dict] = {}
LOCK = threading.Lock()


def _job_dir(job_id: str) -> str:
    return os.path.join(WORK, job_id)


def _segments(job: dict):
    if job.get("transcript") and os.path.exists(job["transcript"]):
        return engine.load_transcript(job["transcript"])
    return []


def _load_source(payload: dict) -> dict:
    job_id = uuid.uuid4().hex[:10]
    src_dir = os.path.join(_job_dir(job_id), "_source")
    os.makedirs(src_dir, exist_ok=True)
    url = (payload.get("url") or "").strip()
    lang = payload.get("lang") or "en"
    transcript = None
    if url:
        video = downloader.download_url(url, src_dir,
                                        max_height=int(payload.get("max_height") or 1080))
        transcript = downloader.download_subtitles(url, src_dir, lang=lang)
        title = os.path.splitext(os.path.basename(video))[0]
    elif payload.get("file_b64"):
        name = re.sub(r"[^A-Za-z0-9._-]", "_", payload.get("filename") or "video.mp4")
        video = os.path.join(src_dir, name)
        with open(video, "wb") as f:
            f.write(base64.b64decode(payload["file_b64"]))
        title = os.path.splitext(name)[0]
        if payload.get("transcript_b64"):
            tname = re.sub(r"[^A-Za-z0-9._-]", "_",
                           payload.get("transcript_name") or "captions.srt")
            transcript = os.path.join(src_dir, tname)
            with open(transcript, "wb") as f:
                f.write(base64.b64decode(payload["transcript_b64"]))
    else:
        raise ValueError("Paste a link or choose a video file.")
    from .cli import probe_duration
    job = {"id": job_id, "video": video, "transcript": transcript,
           "title": title, "duration": probe_duration(video), "url": url}
    with LOCK:
        JOBS[job_id] = job
    segs = _segments(job)
    return {"job": job_id, "title": title, "duration": job["duration"],
            "has_transcript": bool(segs),
            "transcript": [{"i": i + 1, "start": s.start, "end": s.end,
                            "text": s.text} for i, s in enumerate(segs)]}


def _make_clip(job: dict, payload: dict) -> dict:
    from .cli import build_parser, process_video
    args = build_parser().parse_args([])
    args.transcript = job.get("transcript")
    args.lang = payload.get("lang") or "en"
    args.caption_style = payload.get("style") or "hormozi-yellow"
    args.caption_animation = payload.get("animation") or "none"
    args.layout = payload.get("layout") or "crop"
    args.preview = True
    args.topic = job["title"]
    start, end = float(payload["start"]), float(payload["end"])
    args.ranges = f"{start}-{end}"
    out = os.path.join(_job_dir(job["id"]), f"clip-{int(time.time())}")
    manifest = process_video(job["video"], args, out)
    if not manifest:
        raise ValueError("Could not create the clip.")
    clip_dir = os.path.dirname(manifest[0]["file"])
    rel = os.path.relpath(clip_dir, WORK)
    seo = ""
    seo_path = os.path.join(clip_dir, "seo-pack.md")
    if os.path.exists(seo_path):
        seo = open(seo_path, encoding="utf-8").read()
    return {"clip_url": f"/files/{rel}/clip.mp4",
            "preview_url": f"/files/{rel}/preview.jpg",
            "seo": seo, "start": manifest[0]["start"],
            "end": manifest[0]["end"], "text": manifest[0]["text"]}


def _make_preview(job: dict, payload: dict) -> dict:
    from .cli import apply_style_options, build_parser, make_preview
    from .styles import get_style
    args = build_parser().parse_args([])
    args.lang = payload.get("lang") or "en"
    args.caption_animation = payload.get("animation") or "none"
    style = apply_style_options(
        get_style(payload.get("style") or "hormozi-yellow"), args)
    segs = _segments(job)
    start, end = float(payload["start"]), float(payload["end"])
    out = os.path.join(_job_dir(job["id"]), f"preview-{int(time.time()*1000)}.jpg")
    prev = make_preview(job["video"], start, end, segs, style, args, out)
    if not prev:
        raise ValueError("Could not create the preview.")
    text = " ".join(s.text for s in engine.segments_in_range(segs, start, end))
    return {"preview_url": f"/files/{os.path.relpath(prev, WORK)}",
            "text": text}


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ClipForge — Long video to viral Shorts</title>
<style>
:root{--bg:#0a0e16;--panel:#111827;--panel2:#0f172a;--line:#1f2937;
--text:#f3f4f6;--muted:#9ca3af;--accent:#f59e0b;--accent2:#8b5cf6;
--good:#34d399;--radius:16px}
*{box-sizing:border-box}body{margin:0;background:
radial-gradient(900px 500px at 85% -10%,rgba(139,92,246,.22),transparent 60%),
radial-gradient(800px 450px at -10% 0%,rgba(245,158,11,.16),transparent 55%),var(--bg);
color:var(--text);font:15px/1.55 Inter,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
header{display:flex;align-items:center;gap:14px;padding:20px 28px;border-bottom:1px solid var(--line)}
.logo{width:42px;height:42px;border-radius:12px;display:grid;place-items:center;font-size:22px;
background:linear-gradient(135deg,var(--accent),var(--accent2));color:#111;font-weight:900}
h1{font-size:22px;margin:0;letter-spacing:-.02em}h1 span{color:var(--accent)}
.tag{color:var(--muted);font-size:13px}.badge{margin-left:auto;color:var(--good);
border:1px solid #065f46;background:rgba(52,211,153,.08);padding:6px 12px;border-radius:999px;font-size:12.5px}
main{display:grid;grid-template-columns:400px 1fr;gap:20px;padding:22px 28px;max-width:1440px;margin:auto}
@media(max-width:980px){main{grid-template-columns:1fr}}
.card{background:linear-gradient(180deg,var(--panel),var(--panel2));border:1px solid var(--line);
border-radius:var(--radius);padding:20px;box-shadow:0 18px 40px rgba(0,0,0,.35)}
.card h2{font-size:13px;text-transform:uppercase;letter-spacing:.12em;color:var(--muted);margin:0 0 14px}
label{display:block;font-size:13px;color:var(--muted);margin:14px 0 6px}
input[type=text],input[type=url],select{width:100%;background:#0b1220;color:var(--text);
border:1px solid var(--line);border-radius:10px;padding:11px 12px;font-size:14.5px;outline:none}
input:focus,select:focus{border-color:var(--accent);box-shadow:0 0 0 3px rgba(245,158,11,.18)}
.row{display:grid;grid-template-columns:1fr 1fr;gap:12px}
button{cursor:pointer;border:0;border-radius:11px;padding:12px 16px;font-weight:700;font-size:14.5px}
.primary{width:100%;margin-top:16px;color:#161006;background:linear-gradient(135deg,#fbbf24,#f59e0b)}
.primary:hover{filter:brightness(1.07)}.ghost{background:#1f2937;color:var(--text)}
button:disabled{opacity:.45;cursor:not-allowed}
.file{border:1.5px dashed #374151;border-radius:12px;padding:16px;text-align:center;color:var(--muted);cursor:pointer}
.file:hover{border-color:var(--accent);color:var(--text)}
.status{margin-top:14px;font-size:13.5px;color:var(--muted);min-height:20px}
.status.err{color:#f87171}.status.ok{color:var(--good)}
#transcript{max-height:560px;overflow:auto;display:flex;flex-direction:column;gap:6px}
.line{display:flex;gap:12px;padding:10px 12px;border:1px solid transparent;border-radius:10px;cursor:pointer;text-align:left;background:transparent;color:var(--text);width:100%;font-weight:400}
.line:hover{background:#162033}.line.sel{border-color:var(--accent);background:rgba(245,158,11,.09)}
.time{color:var(--accent);font-variant-numeric:tabular-nums;font-size:12.5px;white-space:nowrap;padding-top:2px}
.empty{color:var(--muted);padding:28px 8px;text-align:center}
#previewWrap{display:none;text-align:center}
#previewWrap img,#previewWrap video{max-height:520px;max-width:100%;border-radius:14px;border:1px solid var(--line)}
#capText{color:var(--muted);font-size:13.5px;margin-top:10px}
a.dl{display:inline-block;margin-top:14px;background:var(--good);color:#06281c;
padding:11px 18px;border-radius:11px;font-weight:800;text-decoration:none}
pre{white-space:pre-wrap;background:#0b1220;border:1px solid var(--line);
border-radius:12px;padding:14px;font-size:13px;color:#d1d5db;max-height:300px;overflow:auto}
.moment{border:1px solid var(--line);border-radius:10px;padding:10px 12px;margin-top:8px;cursor:pointer;background:#0b1220}
.moment:hover{border-color:var(--accent)}
footer{color:var(--muted);text-align:center;padding:8px 20px 28px;font-size:13px}
</style></head><body>
<header><div class="logo">⚡</div><div><h1>Clip<span>Forge</span></h1>
<div class="tag">Long video → viral Shorts · exact moments · complete sentences</div></div>
<div class="badge">Zero key · Zero watermark · Local</div></header>
<main>
<section class="card"><h2>1 · Load video</h2>
<label>YouTube / Twitch / Vimeo link</label>
<input id="url" type="url" placeholder="https://www.youtube.com/watch?v=…">
<label>or your own video file</label>
<div class="file" id="drop">📁 Choose a file or drop it here<input id="file" type="file" accept="video/*" hidden></div>
<div class="row"><div><label>Language</label><select id="lang">__LANGS__</select></div>
<div><label>Caption style (70)</label><select id="style">__STYLES__</select></div></div>
<div class="row"><div><label>Caption animation</label><select id="animation">
<option value="none">None</option><option value="word-pop">Word-by-word pop</option>
<option value="karaoke">Karaoke highlight</option><option value="fade">Fade in</option>
<option value="slide-up">Slide up</option><option value="bounce">Bounce</option>
<option value="typewriter">Typewriter</option><option value="scale-punch">Scale punch</option>
</select></div><div></div></div>
<div class="row"><div><label>Layout</label><select id="layout">
<option value="crop">Full-screen crop</option><option value="blur">Blur background</option>
<option value="split">Split (facecam+game)</option><option value="fit">Fit + colour</option></select></div>
<div><label>Link quality</label><select id="height">
<option value="1080">1080p</option><option value="720">720p</option><option value="480">480p</option></select></div></div>
<button class="primary" id="load">Load video + captions</button>
<div class="status" id="status"></div>
<h2 style="margin-top:24px">2 · Find a moment</h2>
<label>Type a word or phrase</label>
<input id="find" type="text" placeholder='e.g. elephants'>
<button class="ghost" id="findBtn" style="width:100%;margin-top:10px" disabled>Search transcript</button>
<div id="moments"></div>
<h2 style="margin-top:24px">3 · Create clip</h2>
<div class="row"><div><label>Start (seconds)</label><input id="start" type="text" value="0"></div>
<div><label>End (seconds)</label><input id="end" type="text" value="30"></div></div>
<button class="ghost" id="previewBtn" style="width:100%;margin-top:12px" disabled>Preview captions</button>
<button class="primary" id="clipBtn" disabled>⚡ Create clip</button>
</section>
<section style="display:flex;flex-direction:column;gap:20px">
<div class="card"><h2>Transcript — click a line to select the moment</h2>
<div id="transcript"><div class="empty">Paste a link — all captions will appear here with timestamps.</div></div></div>
<div class="card" id="previewWrap"><h2>Preview — captions on video</h2>
<div id="media"></div><div id="capText"></div><div id="dl"></div>
<pre id="seo" style="display:none;text-align:left"></pre></div>
</section></main>
<footer>ClipForge open-source · your video never leaves your computer</footer>
<script>
let job=null,fileData=null;
const $=id=>document.getElementById(id);
const fmt=s=>`${String(Math.floor(s/60)).padStart(2,'0')}:${(s%60).toFixed(2).padStart(5,'0')}`;
function status(m,cls=''){const e=$('status');e.textContent=m;e.className='status '+cls}
async function api(path,body){const r=await fetch(path,{method:'POST',
headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
const d=await r.json();if(!r.ok)throw new Error(d.error||'Error');return d}
$('drop').onclick=()=>$('file').click();
$('file').onchange=e=>readFile(e.target.files[0]);
$('drop').ondragover=e=>e.preventDefault();
$('drop').ondrop=e=>{e.preventDefault();readFile(e.dataTransfer.files[0])};
function readFile(f){if(!f)return;const r=new FileReader();
r.onload=()=>{fileData={filename:f.name,file_b64:r.result.split(',')[1]};
$('drop').textContent='🎬 '+f.name};r.readAsDataURL(f)}
function selectMoment(start,end,el){$('start').value=start.toFixed(2);$('end').value=end.toFixed(2);
document.querySelectorAll('.line').forEach(x=>x.classList.remove('sel'));
if(el)el.classList.add('sel');preview()}
$('load').onclick=async()=>{status('Downloading… fetching captions too');
$('load').disabled=true;
try{const d=await api('/api/load',{url:$('url').value.trim(),lang:$('lang').value,
max_height:+$('height').value,...(fileData||{})});
job=d.job;status(`✓ ${d.title} · ${fmt(d.duration)} · ${d.transcript.length} captions`,'ok');
const t=$('transcript');t.innerHTML=d.transcript.length?'':'<div class="empty">No captions found for this video. Enter a range manually or add an .srt transcript.</div>';
d.transcript.forEach(s=>{const b=document.createElement('button');b.className='line';
b.innerHTML=`<span class="time">${fmt(s.start)}</span><span></span>`;
b.lastChild.textContent=s.text;
b.onclick=()=>selectMoment(Math.max(0,s.start-2),Math.min(d.duration,s.end+12),b);
t.appendChild(b)});
['findBtn','previewBtn','clipBtn'].forEach(i=>$(i).disabled=false);
}catch(e){status(e.message,'err')}finally{$('load').disabled=false}};
$('findBtn').onclick=async()=>{try{const d=await api('/api/find',{job,query:$('find').value});
const m=$('moments');m.innerHTML=d.moments.length?'':'<div class="status err">Not found. Check the transcript.</div>';
d.moments.forEach(p=>{const div=document.createElement('div');div.className='moment';
div.innerHTML=`<span class="time">${fmt(p.match_time)}</span> `;div.append(document.createTextNode(p.text));
div.onclick=()=>selectMoment(p.start,p.end);m.appendChild(div)});
}catch(e){status(e.message,'err')}};
async function preview(){if(!job)return;
try{const d=await api('/api/preview',{job,start:+$('start').value,end:+$('end').value,
style:$('style').value,animation:$('animation').value,lang:$('lang').value});
$('previewWrap').style.display='block';
$('media').innerHTML=`<img src="${d.preview_url}" alt="Caption preview">`;
$('capText').textContent=d.text?'Captions: '+d.text:'';
}catch(e){status(e.message,'err')}}
$('previewBtn').onclick=preview;
$('clipBtn').onclick=async()=>{status('Creating clip…');$('clipBtn').disabled=true;
try{const d=await api('/api/clip',{job,start:+$('start').value,end:+$('end').value,
style:$('style').value,animation:$('animation').value,lang:$('lang').value,layout:$('layout').value});
$('previewWrap').style.display='block';
$('media').innerHTML=`<video src="${d.clip_url}" controls autoplay muted loop playsinline></video>`;
$('capText').textContent=d.text?'Captions: '+d.text:'';
$('dl').innerHTML=`<a class="dl" href="${d.clip_url}" download>⬇ Download clip</a>`;
const seo=$('seo');seo.style.display='block';seo.textContent=d.seo;
status('✓ Clip is ready','ok');
}catch(e){status(e.message,'err')}finally{$('clipBtn').disabled=false}};
</script></body></html>"""


def _page() -> bytes:
    langs = "".join(
        f'<option value="{code}">{info["name"]}</option>'
        for code, info in LANGUAGES.items())
    styles = "".join(f'<option value="{s.name}">{s.name}</option>'
                     for s in STYLES)
    return PAGE.replace("__LANGS__", langs).replace("__STYLES__", styles).encode()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # quiet
        pass

    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            return self._send(200, _page(), "text/html; charset=utf-8")
        if path.startswith("/files/"):
            rel = unquote(path[len("/files/"):])
            full = os.path.normpath(os.path.join(WORK, rel))
            if not full.startswith(WORK) or not os.path.isfile(full):
                return self._send(404, {"error": "file not found"})
            ctype = ("video/mp4" if full.endswith(".mp4") else
                     "image/jpeg" if full.endswith((".jpg", ".jpeg")) else
                     "application/octet-stream")
            with open(full, "rb") as f:
                return self._send(200, f.read(), ctype)
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length) or b"{}")
            path = urlparse(self.path).path
            if path == "/api/load":
                return self._send(200, _load_source(payload))
            job = JOBS.get(payload.get("job") or "")
            if not job:
                return self._send(400, {"error": "Load a video first."})
            if path == "/api/find":
                picks = engine.find_moments(_segments(job),
                                            payload.get("query") or "",
                                            duration=job["duration"])
                return self._send(200, {"moments": picks})
            if path == "/api/preview":
                return self._send(200, _make_preview(job, payload))
            if path == "/api/clip":
                return self._send(200, _make_clip(job, payload))
            return self._send(404, {"error": "not found"})
        except downloader.DownloadError as e:
            return self._send(400, {"error": str(e)})
        except Exception as e:  # clean error for the user, never crash
            return self._send(400, {"error": str(e)})


def serve(port: int = 7861, host: str = "127.0.0.1"):
    os.makedirs(WORK, exist_ok=True)
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"ClipForge WebUI: http://{host}:{port}  (press Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
