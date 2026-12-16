package com.clipforge.app;

import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ContentValues;
import android.content.Context;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.MediaStore;
import android.util.Base64;
import android.webkit.JavascriptInterface;
import android.widget.Toast;

import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStream;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;

public class Bridge {
    private final MainActivity activity;

    Bridge(MainActivity activity) {
        this.activity = activity;
    }

    // Native fetch: the WebView page cannot read youtube.com responses
    // (CORS), so captions are fetched here and handed back to JS.
    @JavascriptInterface
    public void fetchText(final String id, final String url) {
        fetch(id, url, null, null);
    }

    @JavascriptInterface
    public void fetchJson(final String id, final String url, final String body) {
        fetch(id, url, body, null);
    }

    // Header-aware variants: YouTube caption tracks only come back usable
    // for specific app clients (iOS / Android VR), and those clients must
    // send their own User-Agent and X-YouTube-Client-* headers. A browser
    // UA with an iOS client body gets rejected / PO-token gated tracks.
    @JavascriptInterface
    public void fetchTextH(final String id, final String url, final String headers) {
        fetch(id, url, null, headers);
    }

    @JavascriptInterface
    public void fetchJsonH(final String id, final String url, final String body,
                           final String headers) {
        fetch(id, url, body, headers);
    }

    private void fetch(final String id, final String url, final String body,
                       final String headers) {
        new Thread(new FetchRunnable(activity, id, url, body, headers)).start();
    }

    // Native clip cutter for YouTube/Vimeo streams (see ClipMaker).
    @JavascriptInterface
    public void makeClip(final String id, final String videoUrl,
                         final String audioUrl, final double startSec,
                         final double endSec, final String userAgent) {
        new Thread(new ClipMaker(activity, id, videoUrl, audioUrl,
                (long) (startSec * 1000), (long) (endSec * 1000),
                userAgent)).start();
    }

    // Auto-captions (offline Vosk speech recognition, see AutoCaptions).
    @JavascriptInterface
    public boolean autoModelReady(String lang) {
        return AutoCaptions.modelReady(activity, lang);
    }

    private File pcmFile() {
        return new File(activity.getCacheDir(), "autocap-input.pcm");
    }

    @JavascriptInterface
    public String autoPcmBegin() {
        try {
            File f = pcmFile();
            if (f.exists()) f.delete();
            new FileOutputStream(f).close();
            return "ok";
        } catch (Exception e) {
            return "error: " + e.getMessage();
        }
    }

    @JavascriptInterface
    public String autoPcmChunk(String base64) {
        try {
            byte[] data = Base64.decode(base64, Base64.DEFAULT);
            FileOutputStream out = new FileOutputStream(pcmFile(), true);
            out.write(data);
            out.close();
            return "ok";
        } catch (Exception e) {
            return "error: " + e.getMessage();
        }
    }

    @JavascriptInterface
    public void autoPcmRun(final String id, final String lang) {
        new Thread(new AutoCaptions(activity, id, lang, null, null,
                pcmFile())).start();
    }

    @JavascriptInterface
    public void autoMedia(final String id, final String url,
                          final String userAgent, final String lang) {
        autoMediaRange(id, url, userAgent, lang, 0, 0, "");
    }

    // Selected-range auto-captions: only Start-End seconds are
    // recognised, and the downloaded audio is cached per video so a
    // second range/language never downloads again.
    @JavascriptInterface
    public void autoMediaRange(final String id, final String url,
                               final String userAgent, final String lang,
                               final double startSec, final double endSec,
                               final String cacheKey) {
        new Thread(new AutoCaptions(activity, id, lang, url, userAgent,
                null, startSec, endSec, cacheKey)).start();
    }

    // Reliable copy for the SEO pack (WebView clipboard API is flaky).
    @JavascriptInterface
    public String copyText(String text) {
        try {
            ClipboardManager cm = (ClipboardManager) activity
                    .getSystemService(Context.CLIPBOARD_SERVICE);
            cm.setPrimaryClip(ClipData.newPlainText("ClipForge", text));
            activity.runOnUiThread(new ToastRunnable(activity, "Copied ✓"));
            return "ok";
        } catch (Exception e) {
            return "error: " + e.getMessage();
        }
    }

    @JavascriptInterface
    public String saveClip(String base64, String filename) {
        try {
            byte[] data = Base64.decode(base64, Base64.DEFAULT);
            String name = filename.replaceAll("[^A-Za-z0-9._-]", "_");
            if (Build.VERSION.SDK_INT >= 29) {
                ContentValues v = new ContentValues();
                v.put(MediaStore.Downloads.DISPLAY_NAME, name);
                v.put(MediaStore.Downloads.MIME_TYPE,
                        name.endsWith(".srt") ? "text/plain"
                        : name.endsWith(".mp4") ? "video/mp4" : "video/webm");
                v.put(MediaStore.Downloads.RELATIVE_PATH,
                        Environment.DIRECTORY_DOWNLOADS + "/ClipForge");
                Uri uri = activity.getContentResolver().insert(
                        MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
                if (uri == null) return "error: could not create file";
                OutputStream out = activity.getContentResolver().openOutputStream(uri);
                out.write(data);
                out.close();
            } else {
                File dir = new File(activity.getExternalFilesDir(
                        Environment.DIRECTORY_DOWNLOADS), "ClipForge");
                if (!dir.exists()) dir.mkdirs();
                FileOutputStream out = new FileOutputStream(new File(dir, name));
                out.write(data);
                out.close();
            }
            activity.runOnUiThread(new ToastRunnable(activity,
                    "Saved to Downloads/ClipForge/" + name));
            return "ok";
        } catch (Exception e) {
            return "error: " + e.getMessage();
        }
    }
}
