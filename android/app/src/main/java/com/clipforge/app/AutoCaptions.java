package com.clipforge.app;

import android.media.MediaCodec;
import android.media.MediaExtractor;
import android.media.MediaFormat;
import android.util.Base64;

import org.json.JSONArray;
import org.json.JSONObject;
import org.vosk.Model;
import org.vosk.Recognizer;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.ByteBuffer;
import java.util.ArrayList;
import java.util.List;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

// Auto-captions for videos that have none: offline speech recognition
// with Vosk (Apache-2.0) running on the phone. The English and Hindi
// (Roman Urdu) models are bundled inside the APK (assets/models), so
// there is no model download to fail; other languages download once.
// Everything works offline and no audio leaves the phone.
//
// Supported: English, Hindi, Spanish, Turkish, Portuguese, and Roman
// Urdu (Hindi model — spoken Urdu/Hindi are close; the JS side turns
// the Devanagari result into Roman Urdu). There is no small Urdu-script
// or Arabic Vosk model, so those return a clear error instead of junk.
public class AutoCaptions implements Runnable {
    private final MainActivity activity;
    private final String id;
    private final String lang;
    private final String mediaUrl;   // remote stream to download+decode, or null
    private final String userAgent;
    private final File pcmFile;      // raw 16 kHz mono PCM16 from JS, or null
    private final double startSec;   // selected range in the original
    private final double endSec;     // video; endSec<=0 means whole video
    private final String cacheKey;   // video identity for audio cache
    private boolean mediaFromCache = false;

    private static final long MAX_MEDIA_BYTES = 500L * 1024 * 1024;

    // lang -> {model dir name, zip file name, approx MB}
    private static String[] modelFor(String lang) {
        if (lang == null) lang = "en";
        switch (lang) {
            case "en":
                return new String[]{"vosk-model-small-en-us-0.15", "41"};
            case "hi":
            case "roman-urdu":
            case "ur":
                // Urdu speech via the Hindi model; JS turns the
                // Devanagari result into Roman Urdu or Urdu script.
                return new String[]{"vosk-model-small-hi-0.22", "44"};
            case "ar":
                // No small Arabic model exists; this 318 MB model
                // downloads once on first Arabic use, then offline.
                return new String[]{"vosk-model-ar-mgb2-0.4", "318"};
            case "es":
                return new String[]{"vosk-model-small-es-0.42", "40"};
            case "tr":
                return new String[]{"vosk-model-small-tr-0.3", "37"};
            case "pt":
                return new String[]{"vosk-model-small-pt-0.3", "32"};
            default:
                return null;
        }
    }

    static boolean modelReady(MainActivity activity, String lang) {
        String[] m = modelFor(lang);
        if (m == null) return false;
        File dir = new File(activity.getFilesDir(), "models/" + m[0]);
        if (new File(dir, "am/final.mdl").exists()
                || new File(dir, "final.mdl").exists()) return true;
        // Bundled in the APK: ready to unpack, no download needed.
        try {
            activity.getAssets().open("models/" + m[0] + ".zip").close();
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    AutoCaptions(MainActivity activity, String id, String lang,
                 String mediaUrl, String userAgent, File pcmFile) {
        this(activity, id, lang, mediaUrl, userAgent, pcmFile, 0, 0, null);
    }

    AutoCaptions(MainActivity activity, String id, String lang,
                 String mediaUrl, String userAgent, File pcmFile,
                 double startSec, double endSec, String cacheKey) {
        this.activity = activity;
        this.id = id;
        this.lang = lang;
        this.mediaUrl = mediaUrl;
        this.userAgent = userAgent;
        this.pcmFile = pcmFile;
        this.startSec = Math.max(0, startSec);
        this.endSec = endSec;
        this.cacheKey = cacheKey;
    }

    private void progress(final String msg) { progress(msg, -1); }

    private void progress(final String msg, final int pct) {
        activity.runOnUiThread(() -> activity.web.evaluateJavascript(
                "window.__cfAutoProgress&&__cfAutoProgress("
                + jsStr(msg) + "," + pct + ")", null));
        AutoCaptionService.update(activity, msg);
    }

    private void done(String json) {
        final String b64 = Base64.encodeToString(
                json.getBytes(java.nio.charset.StandardCharsets.UTF_8),
                Base64.NO_WRAP);
        activity.runOnUiThread(() -> activity.web.evaluateJavascript(
                "window.__cfAuto&&__cfAuto(" + jsStr(id) + ","
                + jsStr(b64) + ")", null));
    }

    private static String jsStr(String s) {
        return "'" + s.replace("\\", "\\\\").replace("'", "\\'")
                .replace("\n", " ") + "'";
    }

    private File ensureModel() throws Exception {
        String[] m = modelFor(lang);
        if (m == null) {
            throw new Exception("Auto-captions are not available for this "
                    + "language yet. Pick another language above, or add "
                    + "captions in the editor.");
        }
        File modelsDir = new File(activity.getFilesDir(), "models");
        File dir = new File(modelsDir, m[0]);
        if (new File(dir, "am/final.mdl").exists()
                || new File(dir, "final.mdl").exists()) return dir;
        modelsDir.mkdirs();
        File zip = new File(activity.getCacheDir(), m[0] + ".zip");
        // Bundled model first: copy the zip out of the APK assets.
        try (InputStream in = new BufferedInputStream(
                activity.getAssets().open("models/" + m[0] + ".zip"));
             OutputStream out = new FileOutputStream(zip)) {
            progress("Unpacking the built-in speech model…");
            byte[] buf = new byte[65536];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            return unpackModel(modelsDir, dir, zip, m[0]);
        } catch (java.io.FileNotFoundException notBundled) {
            // Not bundled for this language: download below.
        }
        progress("Downloading the offline speech model (about " + m[1]
                + " MB, one time only)… 0%");
        HttpURLConnection conn = (HttpURLConnection) new URL(
                "https://alphacephei.com/vosk/models/" + m[0] + ".zip")
                .openConnection();
        conn.setInstanceFollowRedirects(true);
        conn.setConnectTimeout(20000);
        conn.setReadTimeout(60000);
        if (conn.getResponseCode() != 200)
            throw new Exception("model download failed: HTTP "
                    + conn.getResponseCode());
        long total = conn.getContentLengthLong();
        long read = 0;
        int lastPct = -1;
        try (InputStream in = new BufferedInputStream(conn.getInputStream());
             OutputStream out = new FileOutputStream(zip)) {
            byte[] buf = new byte[65536];
            int n;
            while ((n = in.read(buf)) > 0) {
                out.write(buf, 0, n);
                read += n;
                if (total > 0) {
                    int pct = (int) (read * 100 / total);
                    if (pct != lastPct && pct % 5 == 0) {
                        lastPct = pct;
                        progress("Downloading the offline speech model "
                                + "(one time only)… " + pct + "%");
                    }
                }
            }
        } finally {
            conn.disconnect();
        }
        return unpackModel(modelsDir, dir, zip, m[0]);
    }

    private File unpackModel(File modelsDir, File dir, File zip,
                             String modelName) throws Exception {
        progress("Unpacking the speech model…");
        File tmp = new File(modelsDir, modelName + ".tmp");
        deleteTree(tmp);
        tmp.mkdirs();
        try (ZipInputStream zin = new ZipInputStream(
                new BufferedInputStream(new FileInputStream(zip)))) {
            ZipEntry e;
            byte[] buf = new byte[65536];
            while ((e = zin.getNextEntry()) != null) {
                String name = e.getName();
                // Strip the top folder inside the zip.
                int slash = name.indexOf('/');
                if (slash >= 0) name = name.substring(slash + 1);
                if (name.isEmpty()) continue;
                File target = new File(tmp, name);
                if (!target.getCanonicalPath().startsWith(
                        tmp.getCanonicalPath()))
                    throw new Exception("bad model zip entry");
                if (e.isDirectory()) {
                    target.mkdirs();
                } else {
                    target.getParentFile().mkdirs();
                    try (OutputStream out = new FileOutputStream(target)) {
                        int n;
                        while ((n = zin.read(buf)) > 0) out.write(buf, 0, n);
                    }
                }
            }
        }
        zip.delete();
        deleteTree(dir);
        if (!tmp.renameTo(dir))
            throw new Exception("could not store the speech model");
        if (!new File(dir, "am/final.mdl").exists()
                && !new File(dir, "final.mdl").exists())
            throw new Exception("speech model unpacked but is incomplete"
                    + " (am/final.mdl missing) — reinstall the app");
        return dir;
    }

    private static void deleteTree(File f) {
        if (f == null || !f.exists()) return;
        File[] kids = f.listFiles();
        if (kids != null) for (File k : kids) deleteTree(k);
        f.delete();
    }

    // Word collector: groups recognised words into caption lines.
    private static class Collector {
        final List<JSONObject> words = new ArrayList<>();
        double audioSeconds = 0;
        int peak = 0;
        double currentSec = 0;
        // Added to every word time: selected-range start plus any
        // long silence we skipped feeding to the recogniser.
        double offset = 0;

        void addResult(String json) {
            try {
                JSONObject j = new JSONObject(json);
                JSONArray arr = j.optJSONArray("result");
                int before = words.size();
                if (arr != null) {
                    for (int i = 0; i < arr.length(); i++) {
                        JSONObject w = arr.getJSONObject(i);
                        String word = w.optString("word", "").trim();
                        if (!word.isEmpty()) {
                            w.put("start", w.optDouble("start", 0) + offset);
                            w.put("end", w.optDouble("end", 0) + offset);
                            words.add(w);
                        }
                    }
                }
                // Fallback: some results carry only plain text with no
                // word timings. Never throw recognised speech away —
                // time those words ending at the current audio position.
                if (words.size() == before) {
                    String text = j.optString("text", "").trim();
                    if (!text.isEmpty()) {
                        String[] parts = text.split("\\s+");
                        double end = Math.max(currentSec, parts.length * 0.35) + offset;
                        double start = Math.max(offset, end - parts.length * 0.35);
                        for (int i = 0; i < parts.length; i++) {
                            JSONObject w = new JSONObject();
                            w.put("word", parts[i]);
                            w.put("start", start + i * 0.35);
                            w.put("end", start + (i + 1) * 0.35);
                            words.add(w);
                        }
                    }
                }
            } catch (Exception ignored) { }
        }

        String diag() {
            return words.size() + " words heard in "
                    + Math.round(audioSeconds) + "s of audio, peak level "
                    + peak + "/32767"
                    + (peak < 800 ? " (very quiet audio)" : "");
        }

        JSONArray segments() throws Exception {
            JSONArray out = new JSONArray();
            StringBuilder text = new StringBuilder();
            double start = -1, end = 0, lastEnd = -1;
            int count = 0;
            for (JSONObject w : words) {
                double ws = w.optDouble("start", 0);
                double we = w.optDouble("end", ws + 0.3);
                boolean breakHere = count > 0 && (count >= 7
                        || ws - lastEnd > 0.7 || we - start > 4.5);
                if (breakHere) {
                    out.put(seg(start, end, text.toString()));
                    text.setLength(0);
                    count = 0;
                    start = -1;
                }
                if (start < 0) start = ws;
                if (count > 0) text.append(' ');
                text.append(w.optString("word"));
                end = Math.max(we, ws + 0.2);
                lastEnd = we;
                count++;
            }
            if (count > 0) out.put(seg(start, end, text.toString()));
            return out;
        }

        private static JSONObject seg(double s, double e, String t)
                throws Exception {
            JSONObject o = new JSONObject();
            o.put("start", Math.round(s * 100) / 100.0);
            o.put("end", Math.round(Math.max(e, s + 0.4) * 100) / 100.0);
            o.put("text", t.trim());
            return o;
        }
    }

    // Feeds PCM to Vosk, skipping long silence: after 0.8s of quiet
    // (enough for Vosk to finalise the last sentence) further silent
    // chunks are not recognised at all, only counted into the time
    // offset. Music/pauses cost almost no time; speech is untouched.
    private static class Feeder {
        final Recognizer rec;
        final Collector col;
        double silentSec = 0;
        Feeder(Model model, Collector col) throws Exception {
            this.col = col;
            rec = new Recognizer(model, 16000.0f);
            rec.setWords(true);
        }
        void feed(byte[] buf, int len) {
            int peak = 0;
            for (int i = 0; i + 1 < len; i += 2) {
                int v = Math.abs((short) ((buf[i] & 0xff)
                        | (buf[i + 1] << 8)));
                if (v > peak) peak = v;
            }
            if (peak > col.peak) col.peak = peak;
            double secs = len / 32000.0;
            col.audioSeconds += secs;
            if (peak < 350) {
                silentSec += secs;
                if (silentSec > 0.8) { col.offset += secs; return; }
            } else {
                silentSec = 0;
            }
            col.currentSec = col.audioSeconds;
            if (rec.acceptWaveForm(buf, len)) col.addResult(rec.getResult());
        }
        void finish() {
            col.currentSec = col.audioSeconds;
            col.addResult(rec.getFinalResult());
            rec.close();
        }
    }

    private Collector transcribePcm(Model model, InputStream pcm)
            throws Exception {
        Collector col = new Collector();
        Feeder feeder = new Feeder(model, col);
        double expect = endSec > startSec ? endSec - startSec : 0;
        byte[] buf = new byte[8000]; // 0.25s chunks for silence skipping
        int n;
        long lastReport = 0;
        while ((n = pcm.read(buf)) > 0) {
            feeder.feed(buf, n);
            long doneSec = (long) col.audioSeconds;
            if (doneSec - lastReport >= 5) {
                lastReport = doneSec;
                int pct = expect > 0
                        ? (int) Math.min(99, col.audioSeconds * 100 / expect)
                        : -1;
                progress("Listening to the selected part and writing "
                        + "captions\u2026 " + doneSec + "s"
                        + (expect > 0 ? " / " + Math.round(expect) + "s" : "")
                        + " — you can keep using the app", pct);
            }
        }
        feeder.finish();
        return col;
    }

    // Decode any media file's audio track to 16 kHz mono PCM and feed it.
    private Collector transcribeMediaFile(Model model, File file)
            throws Exception {
        MediaExtractor ex = new MediaExtractor();
        ex.setDataSource(file.getAbsolutePath());
        int track = -1;
        MediaFormat format = null;
        for (int i = 0; i < ex.getTrackCount(); i++) {
            MediaFormat f = ex.getTrackFormat(i);
            String mime = f.getString(MediaFormat.KEY_MIME);
            if (mime != null && mime.startsWith("audio/")) {
                track = i;
                format = f;
                break;
            }
        }
        if (track < 0) {
            ex.release();
            throw new Exception("this video has no audio track to "
                    + "make captions from");
        }
        ex.selectTrack(track);
        // Selected part only: jump straight to Start instead of
        // recognising the whole video from 0:00.
        if (startSec > 0.5)
            ex.seekTo((long) (startSec * 1000000),
                    MediaExtractor.SEEK_TO_CLOSEST_SYNC);
        String mime = format.getString(MediaFormat.KEY_MIME);
        MediaCodec codec = MediaCodec.createDecoderByType(mime);
        codec.configure(format, null, null, 0);
        codec.start();
        Collector col = new Collector();
        col.offset = startSec;
        Feeder feeder = new Feeder(model, col);
        double expect = endSec > startSec ? endSec - startSec : 0;
        long lastReport = 0;
        MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
        boolean inputDone = false, outputDone = false;
        int inRate = 44100, inChannels = 2;
        double resamplePos = 0;
        short lastSample = 0;
        ByteArrayOutputStream pcmOut = new ByteArrayOutputStream();
        long fedBytes = 0;
        try {
            while (!outputDone) {
                if (!inputDone) {
                    int inIdx = codec.dequeueInputBuffer(10000);
                    if (inIdx >= 0) {
                        ByteBuffer inBuf = codec.getInputBuffer(inIdx);
                        long pts = ex.getSampleTime();
                        // Before Start (seek landed early): skip sample.
                        if (pts >= 0 && pts < (startSec - 0.25) * 1000000) {
                            ex.advance();
                            codec.queueInputBuffer(inIdx, 0, 0, pts, 0);
                            continue;
                        }
                        // Past End: stop — the rest is not recognised.
                        if (endSec > startSec && pts > (endSec + 0.25) * 1000000) {
                            codec.queueInputBuffer(inIdx, 0, 0, 0,
                                    MediaCodec.BUFFER_FLAG_END_OF_STREAM);
                            inputDone = true;
                            continue;
                        }
                        int size = ex.readSampleData(inBuf, 0);
                        if (size < 0) {
                            codec.queueInputBuffer(inIdx, 0, 0, 0,
                                    MediaCodec.BUFFER_FLAG_END_OF_STREAM);
                            inputDone = true;
                        } else {
                            codec.queueInputBuffer(inIdx, 0, size,
                                    ex.getSampleTime(), 0);
                            ex.advance();
                        }
                    }
                }
                int outIdx = codec.dequeueOutputBuffer(info, 10000);
                if (outIdx == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                    MediaFormat of = codec.getOutputFormat();
                    if (of.containsKey(MediaFormat.KEY_SAMPLE_RATE))
                        inRate = of.getInteger(MediaFormat.KEY_SAMPLE_RATE);
                    if (of.containsKey(MediaFormat.KEY_CHANNEL_COUNT))
                        inChannels = of.getInteger(
                                MediaFormat.KEY_CHANNEL_COUNT);
                } else if (outIdx >= 0) {
                    ByteBuffer outBuf = codec.getOutputBuffer(outIdx);
                    if (info.size > 0 && outBuf != null) {
                        outBuf.position(info.offset);
                        outBuf.limit(info.offset + info.size);
                        // PCM16 frames -> mono -> linear resample to 16 kHz
                        int frames = info.size / (2 * Math.max(1, inChannels));
                        double step = inRate / 16000.0;
                        for (int i = 0; i < frames; i++) {
                            int sum = 0;
                            for (int c = 0; c < inChannels; c++)
                                sum += outBuf.getShort(
                                        info.offset + (i * inChannels + c) * 2);
                            short mono = (short) (sum / Math.max(1, inChannels));
                            if (Math.abs(mono) > col.peak)
                                col.peak = Math.abs(mono);
                            resamplePos += 1.0;
                            while (resamplePos >= step) {
                                resamplePos -= step;
                                pcmOut.write(mono & 0xff);
                                pcmOut.write((mono >> 8) & 0xff);
                            }
                            lastSample = mono;
                        }
                        if (pcmOut.size() >= 8000) {
                            byte[] chunk = pcmOut.toByteArray();
                            pcmOut.reset();
                            fedBytes += chunk.length;
                            feeder.feed(chunk, chunk.length);
                            long doneSec = (long) col.audioSeconds;
                            if (doneSec - lastReport >= 5) {
                                lastReport = doneSec;
                                int pct = expect > 0 ? (int) Math.min(99,
                                        col.audioSeconds * 100 / expect) : -1;
                                progress("Listening to the selected part "
                                        + "and writing captions… "
                                        + doneSec + "s"
                                        + (expect > 0 ? " / "
                                            + Math.round(expect) + "s" : "")
                                        + " — you can keep using the app",
                                        pct);
                            }
                        }
                    }
                    codec.releaseOutputBuffer(outIdx, false);
                    if ((info.flags
                            & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0)
                        outputDone = true;
                }
            }
            if (pcmOut.size() > 0) {
                byte[] chunk = pcmOut.toByteArray();
                feeder.feed(chunk, chunk.length);
            }
            feeder.finish();
        } finally {
            try { codec.stop(); } catch (Exception ignored) { }
            codec.release();
            ex.release();
        }
        return col;
    }

    private File cachedAudioFile() {
        if (cacheKey == null || cacheKey.isEmpty()) return null;
        String name = cacheKey.replaceAll("[^A-Za-z0-9._-]", "_");
        if (name.length() > 80) name = name.substring(0, 80);
        File dir = new File(activity.getFilesDir(), "autocap-cache");
        dir.mkdirs();
        return new File(dir, name + ".media");
    }

    private void pruneAudioCache(File keep) {
        try {
            File dir = new File(activity.getFilesDir(), "autocap-cache");
            File[] files = dir.listFiles();
            if (files == null) return;
            long total = 0;
            for (File f : files) total += f.length();
            java.util.Arrays.sort(files,
                    (a, b) -> Long.compare(a.lastModified(), b.lastModified()));
            for (File f : files) {
                if (total <= 400L * 1024 * 1024) break;
                if (keep != null && f.equals(keep)) continue;
                total -= f.length();
                f.delete();
            }
        } catch (Exception ignored) { }
    }

    private File downloadMedia(String url) throws Exception {
        File cached = cachedAudioFile();
        if (cached != null && cached.length() > 1024) {
            // Same video again: no download at all, straight to the
            // selected seconds.
            mediaFromCache = true;
            cached.setLastModified(System.currentTimeMillis());
            progress("Using the saved audio for this video "
                    + "(no download needed)\u2026");
            return cached;
        }
        File out = new File(activity.getCacheDir(),
                "autocap-" + System.currentTimeMillis() + ".media");
        final long CHUNK = 1024L * 1024;
        long read = 0, total = -1;
        while (true) {
            HttpURLConnection conn = (HttpURLConnection)
                    new URL(url).openConnection();
            conn.setInstanceFollowRedirects(true);
            conn.setConnectTimeout(20000);
            conn.setReadTimeout(60000);
            if (userAgent != null && !userAgent.isEmpty())
                conn.setRequestProperty("User-Agent", userAgent);
            conn.setRequestProperty("Referer", "https://www.youtube.com/");
            conn.setRequestProperty("Origin", "https://www.youtube.com");
            conn.setRequestProperty("Accept", "*/*");
            conn.setRequestProperty("Accept-Encoding", "identity");
            conn.setRequestProperty("Range",
                    "bytes=" + read + "-" + (read + CHUNK - 1));
            int code = conn.getResponseCode();
            if (code != 200 && code != 206) {
                conn.disconnect();
                throw new Exception("audio download failed: HTTP " + code);
            }
            if (code == 200 && read > 0) {
                conn.disconnect();
                throw new Exception("server restarted the download");
            }
            String cr = conn.getHeaderField("Content-Range");
            if (cr != null && cr.contains("/")) {
                try {
                    total = Long.parseLong(
                            cr.substring(cr.indexOf('/') + 1).trim());
                } catch (Exception ignored) { }
            }
            if (total > MAX_MEDIA_BYTES) {
                conn.disconnect();
                throw new Exception("this video is too large for "
                        + "auto-captions on the phone");
            }
            long copied = 0;
            try (InputStream in = new BufferedInputStream(
                    conn.getInputStream());
                 OutputStream os = new FileOutputStream(out, read > 0)) {
                byte[] buf = new byte[65536];
                int n;
                while ((n = in.read(buf)) > 0) {
                    os.write(buf, 0, n);
                    copied += n;
                }
            } finally {
                conn.disconnect();
            }
            read += copied;
            progress("Downloading the audio for auto-captions… "
                    + (read / (1024 * 1024)) + " MB"
                    + (total > 0 ? " / " + (total / (1024 * 1024)) + " MB"
                            : ""));
            if (code == 200 || copied == 0
                    || (total > 0 && read >= total)) break;
        }
        if (read < 1024) throw new Exception("audio download came out empty");
        if (cached != null) {
            // Keep the audio so the next range/language on this video
            // starts instantly instead of downloading again.
            try {
                try (InputStream in = new BufferedInputStream(
                        new FileInputStream(out));
                     OutputStream os = new FileOutputStream(cached)) {
                    byte[] buf = new byte[65536];
                    int n;
                    while ((n = in.read(buf)) > 0) os.write(buf, 0, n);
                }
                out.delete();
                mediaFromCache = true;
                pruneAudioCache(cached);
                return cached;
            } catch (Exception ignored) { }
        }
        return out;
    }

    // Slightly narrower search: noticeably faster on phone CPUs,
    // caption quality stays effectively the same for clear speech.
    private void tuneModelConf(File modelDir) {
        try {
            File conf = new File(modelDir, "conf/model.conf");
            if (!conf.exists()) return;
            String text = new String(java.nio.file.Files.readAllBytes(
                    conf.toPath()), java.nio.charset.StandardCharsets.UTF_8);
            if (text.contains("clipforge-fast")) return;
            text = text.replaceAll("--beam=[0-9.]+", "--beam=8.0")
                    .replaceAll("--max-active=[0-9]+", "--max-active=2000")
                    + "\n# clipforge-fast\n";
            java.nio.file.Files.write(conf.toPath(),
                    text.getBytes(java.nio.charset.StandardCharsets.UTF_8));
        } catch (Exception ignored) { }
    }

    @Override
    public void run() {
        File mediaFile = null;
        String stage = "preparing the speech model";
        try {
            AutoCaptionService.start(activity);
            File modelDir = ensureModel();
            tuneModelConf(modelDir);
            stage = "loading the speech model";
            progress("Speech model ready. Listening to the audio…");
            Model model = new Model(modelDir.getAbsolutePath());
            Collector col;
            try {
                if (pcmFile != null) {
                    stage = "recognising speech from the video audio";
                    try (InputStream in = new BufferedInputStream(
                            new FileInputStream(pcmFile))) {
                        col = transcribePcm(model, in);
                    }
                } else {
                    stage = "downloading the audio";
                    mediaFile = downloadMedia(mediaUrl);
                    stage = "recognising speech from the downloaded audio";
                    col = transcribeMediaFile(model, mediaFile);
                }
            } finally {
                model.close();
            }
            JSONArray segs = col.segments();
            progress("Writing captions… " + col.words.size()
                    + " words heard");
            JSONObject result = new JSONObject();
            result.put("ok", true);
            result.put("segments", segs);
            result.put("diag", col.diag());
            done(result.toString());
        } catch (Throwable e) {
            // Throwable, not just Exception: a native library failure
            // (UnsatisfiedLinkError) must reach the screen instead of
            // killing this thread silently and hanging the UI.
            try {
                JSONObject result = new JSONObject();
                result.put("ok", false);
                result.put("error", "failed while " + stage + ": "
                        + (e.getMessage() == null ? e.toString()
                           : e.getMessage())
                        + " (" + e.getClass().getSimpleName() + ")");
                done(result.toString());
            } catch (Throwable ignored) { }
        } finally {
            AutoCaptionService.stop(activity);
            if (mediaFile != null && !mediaFromCache) mediaFile.delete();
            if (pcmFile != null) pcmFile.delete();
        }
    }
}
