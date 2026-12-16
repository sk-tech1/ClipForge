package com.clipforge.app;

import android.media.MediaCodec;
import android.media.MediaExtractor;
import android.media.MediaFormat;
import android.media.MediaMuxer;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.ByteBuffer;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

// Native clip cutter: pulls the selected seconds out of remote
// video/audio streams (YouTube adaptive formats, Vimeo progressive file)
// with MediaExtractor and muxes them into one mp4 in the app cache.
//
// MediaExtractor's own HTTP source cannot open many googlevideo URLs
// (it dies in setDataSource with "Failed to instantiate extractor"),
// so when the direct stream open fails we download the stream to the
// cache with HttpURLConnection (same headers a browser/downloader
// sends, redirects followed) and cut from the local file instead.
// The JS side then loads the clip back through LocalServer and burns
// the edited captions in.
public class ClipMaker implements Runnable {
    private final MainActivity activity;
    private final String id;
    private final String videoUrl;
    private final String audioUrl; // may be null/empty: same file as video
    private final long startMs;
    private final long endMs;
    private final String userAgent;
    private final List<File> tempFiles = new ArrayList<>();

    private static final long MAX_DOWNLOAD_BYTES = 500L * 1024 * 1024;
    private static final String BROWSER_UA =
            "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 "
            + "(KHTML, like Gecko) Chrome/124.0 Mobile Safari/537.36";

    ClipMaker(MainActivity activity, String id, String videoUrl,
              String audioUrl, long startMs, long endMs, String userAgent) {
        this.activity = activity;
        this.id = id;
        this.videoUrl = videoUrl;
        this.audioUrl = audioUrl;
        this.startMs = startMs;
        this.endMs = endMs;
        this.userAgent = userAgent;
    }

    private void progress(final String msg) {
        activity.runOnUiThread(() -> activity.web.evaluateJavascript(
                "window.__cfClipProgress&&__cfClipProgress("
                + jsStr(msg) + ")", null));
    }

    private void done(final String result) {
        activity.runOnUiThread(() -> activity.web.evaluateJavascript(
                "window.__cfClip&&__cfClip(" + jsStr(id) + ","
                + jsStr(result) + ")", null));
    }

    private static String jsStr(String s) {
        return "'" + s.replace("\\", "\\\\").replace("'", "\\'")
                .replace("\n", " ") + "'";
    }

    private Map<String, String> headers() {
        Map<String, String> h = new HashMap<>();
        if (userAgent != null && !userAgent.isEmpty())
            h.put("User-Agent", userAgent);
        h.put("Referer", "https://www.youtube.com/");
        return h;
    }

    private static int findTrack(MediaExtractor ex, String prefix) {
        for (int i = 0; i < ex.getTrackCount(); i++) {
            String mime = ex.getTrackFormat(i)
                    .getString(MediaFormat.KEY_MIME);
            if (mime != null && mime.startsWith(prefix)) return i;
        }
        return -1;
    }

    // Open an extractor on a remote stream. Direct HTTP first (fast,
    // range-based); if MediaExtractor refuses the URL — the common
    // googlevideo failure — download to cache and open the local file.
    private MediaExtractor openStream(String url, String label,
                                      String cacheName) throws Exception {
        MediaExtractor ex = new MediaExtractor();
        try {
            ex.setDataSource(url, headers());
            if (ex.getTrackCount() > 0) return ex;
            throw new Exception("no tracks in stream");
        } catch (Exception direct) {
            try { ex.release(); } catch (Exception ignored) { }
            progress("Direct stream blocked — downloading the " + label
                    + " first, then cutting…");
        }
        File file = download(url, label, cacheName);
        MediaExtractor local = new MediaExtractor();
        try {
            local.setDataSource(file.getAbsolutePath());
        } catch (Exception e) {
            try { local.release(); } catch (Exception ignored) { }
            throw new Exception("downloaded " + label
                    + " could not be opened (" + e.getMessage() + ")");
        }
        if (local.getTrackCount() == 0) {
            local.release();
            throw new Exception("downloaded " + label + " has no tracks");
        }
        return local;
    }

    private File download(String url, String label,
                          String cacheName) throws Exception {
        // googlevideo 403s are picky about identity + request shape, so
        // try the full matrix before giving up: the stream's own client
        // identity, no referer, a plain browser, small range chunks,
        // and finally one plain whole-file GET. Each attempt restarts
        // the file, so a blocked attempt never corrupts the next.
        // {userAgent, referer, chunkBytes} — chunk 0 = no Range header.
        String[][] attempts = {
            {userAgent, "https://www.youtube.com/", "1048576"},
            {userAgent, null, "1048576"},
            {BROWSER_UA, "https://www.youtube.com/", "1048576"},
            {userAgent, "https://www.youtube.com/", "8388608"},
            {null, null, "1048576"},
            {userAgent, "https://www.youtube.com/", "0"},
            {BROWSER_UA, null, "0"},
        };
        Exception last = null;
        for (int i = 0; i < attempts.length; i++) {
            try {
                if (i > 0) progress("Download blocked (" + last.getMessage()
                        + ") — trying another way (" + (i + 1) + "/"
                        + attempts.length + ")…");
                return downloadOnce(url, label, cacheName,
                        attempts[i][0], attempts[i][1],
                        Long.parseLong(attempts[i][2]));
            } catch (Exception e) {
                last = e;
                // Only identity/range problems are worth retrying with a
                // different shape; a too-large file stays too large.
                if (e.getMessage() != null
                        && e.getMessage().contains("too large")) throw e;
            }
        }
        throw new Exception("could not download the " + label + " ("
                + (last == null ? "unknown" : last.getMessage())
                + ") after " + attempts.length + " tries");
    }

    // Download in 8 MB range chunks: googlevideo commonly 403s or
    // throttles a plain full-file GET, while range requests (what
    // browsers and yt-dlp send) go through. Servers that ignore the
    // Range header answer 200 with the whole file — handled too.
    private File downloadOnce(String url, String label, String cacheName,
                              String ua, String referer, long chunkBytes)
            throws Exception {
        final long CHUNK = chunkBytes > 0 ? chunkBytes : Long.MAX_VALUE;
        File out = new File(activity.getCacheDir(), cacheName);
        if (out.exists()) out.delete();
        tempFiles.add(out);
        long read = 0;
        long total = -1;
        while (true) {
            HttpURLConnection conn = null;
            try {
                conn = (HttpURLConnection) new URL(url).openConnection();
                conn.setInstanceFollowRedirects(true);
                conn.setConnectTimeout(20000);
                conn.setReadTimeout(60000);
                if (ua != null && !ua.isEmpty())
                    conn.setRequestProperty("User-Agent", ua);
                if (referer != null)
                    conn.setRequestProperty("Referer", referer);
                conn.setRequestProperty("Origin",
                        "https://www.youtube.com");
                conn.setRequestProperty("Accept", "*/*");
                // Client UAs ending in "gzip" must not trigger a gzipped
                // media body; identity keeps the bytes exactly as stored.
                conn.setRequestProperty("Accept-Encoding", "identity");
                if (chunkBytes > 0)
                    conn.setRequestProperty("Range",
                            "bytes=" + read + "-" + (read + CHUNK - 1));
                int code = conn.getResponseCode();
                if (code == 200) {
                    // Range ignored: whole file in this one response.
                    if (read > 0)
                        throw new Exception("server restarted the "
                                + "download mid-way");
                    total = conn.getContentLengthLong();
                    checkSize(total);
                    read += copy(conn, out, false, label, 0, total);
                    break;
                }
                if (code != 206)
                    throw new Exception("HTTP " + code);
                long[] range = parseContentRange(
                        conn.getHeaderField("Content-Range"));
                if (range != null && range[0] != read)
                    throw new Exception("server sent the wrong part "
                            + "of the file");
                if (range != null && range[1] > 0) total = range[1];
                checkSize(total);
                long copied = copy(conn, out, read > 0, label, read, total);
                if (copied == 0)
                    throw new Exception("download stopped mid-way");
                read += copied;
                if (total > 0 && read >= total) break;
                if (total <= 0 && copied < CHUNK) break;
            } finally {
                if (conn != null) conn.disconnect();
            }
        }
        if (read < 1024)
            throw new Exception("download came out empty");
        return out;
    }

    private void checkSize(long total) throws Exception {
        if (total > MAX_DOWNLOAD_BYTES)
            throw new Exception("video file is too large to download "
                    + "on the phone (" + (total / 1048576)
                    + " MB) — use a shorter/lower-quality video "
                    + "or desktop ClipForge");
    }

    // "bytes 0-8388607/12345678" -> {start, total}; total -1 if "*".
    private static long[] parseContentRange(String header) {
        if (header == null) return null;
        try {
            String s = header.trim().toLowerCase()
                    .replace("bytes", "").trim();
            int dash = s.indexOf('-');
            int slash = s.indexOf('/');
            long start = Long.parseLong(s.substring(0, dash).trim());
            String tot = s.substring(slash + 1).trim();
            long total = tot.equals("*") ? -1 : Long.parseLong(tot);
            return new long[]{start, total};
        } catch (Exception e) {
            return null;
        }
    }

    private long copy(HttpURLConnection conn, File out, boolean append,
                      String label, long base, long total)
            throws Exception {
        long copied = 0;
        long lastReport = 0;
        byte[] buf = new byte[128 * 1024];
        try (InputStream in = conn.getInputStream();
             FileOutputStream fos = new FileOutputStream(out, append)) {
            int n;
            while ((n = in.read(buf)) != -1) {
                fos.write(buf, 0, n);
                copied += n;
                long read = base + copied;
                if (read > MAX_DOWNLOAD_BYTES)
                    throw new Exception("video file is too large "
                            + "to download on the phone");
                long now = System.currentTimeMillis();
                if (now - lastReport > 1200) {
                    lastReport = now;
                    if (total > 0)
                        progress("Downloading " + label + "… "
                                + (read * 100 / total) + "% ("
                                + (read / 1048576) + "/"
                                + (total / 1048576) + " MB)");
                    else
                        progress("Downloading " + label + "… "
                                + (read / 1048576) + " MB");
                }
            }
        }
        return copied;
    }

    @Override
    public void run() {
        MediaExtractor vEx = null, aEx = null;
        MediaMuxer muxer = null;
        // Unique file names per job: a retry can never overwrite a
        // download or clip another job is still using.
        String tag = id.replaceAll("[^A-Za-z0-9]", "");
        if (tag.isEmpty()) tag = "job";
        try {
            progress("Connecting to the video stream…");
            vEx = openStream(videoUrl, "video",
                    "clipforge-" + tag + "-src-video.mp4");
            int vTrack = findTrack(vEx, "video/");
            if (vTrack < 0) throw new Exception("no video track in stream");
            vEx.selectTrack(vTrack);
            MediaFormat vFmt = vEx.getTrackFormat(vTrack);

            boolean separateAudio = audioUrl != null && !audioUrl.isEmpty()
                    && !audioUrl.equals(videoUrl);
            int aTrack = -1;
            MediaFormat aFmt = null;
            if (separateAudio) {
                aEx = openStream(audioUrl, "audio",
                        "clipforge-" + tag + "-src-audio.m4a");
                aTrack = findTrack(aEx, "audio/");
                if (aTrack >= 0) {
                    aEx.selectTrack(aTrack);
                    aFmt = aEx.getTrackFormat(aTrack);
                }
            } else {
                aTrack = findTrack(vEx, "audio/");
                if (aTrack >= 0) {
                    vEx.selectTrack(aTrack);
                    aFmt = vEx.getTrackFormat(aTrack);
                }
            }

            File out = new File(activity.getCacheDir(),
                    "clipforge-" + tag + "-clip.mp4");
            if (out.exists()) out.delete();
            muxer = new MediaMuxer(out.getAbsolutePath(),
                    MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4);
            int vOut = muxer.addTrack(vFmt);
            int aOut = aFmt != null ? muxer.addTrack(aFmt) : -1;
            muxer.start();

            long startUs = startMs * 1000L;
            long endUs = endMs * 1000L;
            // Start at the keyframe at/before the requested start so the
            // clip decodes cleanly; timestamps are rebased to that point.
            vEx.seekTo(startUs, MediaExtractor.SEEK_TO_PREVIOUS_SYNC);
            long baseUs = Math.max(0, vEx.getSampleTime());
            if (aEx != null) aEx.seekTo(baseUs,
                    MediaExtractor.SEEK_TO_CLOSEST_SYNC);

            progress("Cutting clip " + (startMs / 1000) + "s–"
                    + (endMs / 1000) + "s…");
            ByteBuffer buf = ByteBuffer.allocate(1024 * 1024);
            MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();

            // Interleave by timestamp from the two extractors.
            boolean vDone = false, aDone = aFmt == null;
            long lastReport = 0;
            while (!vDone || !aDone) {
                long vTime = vDone ? Long.MAX_VALUE : vEx.getSampleTime();
                long aTime = aDone ? Long.MAX_VALUE
                        : (separateAudio ? aEx.getSampleTime() : Long.MAX_VALUE);
                if (!separateAudio) {
                    // Single file: samples arrive interleaved already.
                    int track = vEx.getSampleTrackIndex();
                    long t = vEx.getSampleTime();
                    if (track < 0 || t < 0 || t > endUs) break;
                    int size = vEx.readSampleData(buf, 0);
                    if (size < 0) break;
                    info.offset = 0;
                    info.size = size;
                    info.presentationTimeUs = Math.max(0, t - baseUs);
                    info.flags = (vEx.getSampleFlags()
                            & MediaExtractor.SAMPLE_FLAG_SYNC) != 0
                            ? MediaCodec.BUFFER_FLAG_KEY_FRAME : 0;
                    muxer.writeSampleData(track == vTrack ? vOut : aOut,
                            buf, info);
                    vEx.advance();
                    continue;
                }
                if (vTime == -1 && aTime == -1) break;
                boolean takeVideo = vTime <= aTime;
                MediaExtractor src = takeVideo ? vEx : aEx;
                long t = takeVideo ? vTime : aTime;
                if (t < 0 || t > endUs) {
                    if (takeVideo) vDone = true; else aDone = true;
                    continue;
                }
                int size = src.readSampleData(buf, 0);
                if (size < 0) {
                    if (takeVideo) vDone = true; else aDone = true;
                    continue;
                }
                info.offset = 0;
                info.size = size;
                info.presentationTimeUs = Math.max(0, t - baseUs);
                info.flags = (src.getSampleFlags()
                        & MediaExtractor.SAMPLE_FLAG_SYNC) != 0
                        ? MediaCodec.BUFFER_FLAG_KEY_FRAME : 0;
                muxer.writeSampleData(takeVideo ? vOut : aOut, buf, info);
                src.advance();
                long now = System.currentTimeMillis();
                if (now - lastReport > 1500) {
                    lastReport = now;
                    long pct = Math.min(99, Math.max(1,
                            (t - baseUs) * 100 / Math.max(1, endUs - baseUs)));
                    progress("Cutting clip… " + pct + "%");
                }
            }
            muxer.stop();
            muxer.release();
            muxer = null;
            if (!out.exists() || out.length() < 1024)
                throw new Exception("clip came out empty");
            int port = LocalServer.get().serve(out);
            if (port < 0) throw new Exception("local server failed");
            progress("Clip cut (" + (out.length() / 1024) + " KB). "
                    + "Now burning captions…");
            done("http://127.0.0.1:" + port + "/clip.mp4?t="
                    + System.currentTimeMillis());
        } catch (Throwable e) {
            String msg = e.getMessage();
            done("error: " + (msg == null ? e.toString() : msg)
                    + " (" + e.getClass().getSimpleName() + ")");
        } finally {
            try { if (muxer != null) muxer.release(); } catch (Exception ignored) { }
            try { if (vEx != null) vEx.release(); } catch (Exception ignored) { }
            try { if (aEx != null) aEx.release(); } catch (Exception ignored) { }
            for (File f : tempFiles) {
                try { f.delete(); } catch (Exception ignored) { }
            }
        }
    }
}
