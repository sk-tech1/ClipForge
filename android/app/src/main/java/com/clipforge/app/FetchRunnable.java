package com.clipforge.app;

import android.util.Base64;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

public class FetchRunnable implements Runnable {
    private final MainActivity activity;
    private final String id;
    private final String url;
    private final String body;
    private final String headersJson;

    FetchRunnable(MainActivity activity, String id, String url, String body,
                  String headersJson) {
        this.activity = activity;
        this.id = id;
        this.url = url;
        this.body = body;
        this.headersJson = headersJson;
    }

    @Override
    public void run() {
        String result = "";
        try {
            HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
            c.setConnectTimeout(15000);
            c.setReadTimeout(20000);
            c.setRequestProperty("User-Agent",
                "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
                + "(KHTML, like Gecko) Chrome/126.0 Mobile Safari/537.36");
            c.setRequestProperty("Accept-Language", "en-US,en;q=0.9");
            c.setRequestProperty("Referer", "https://www.youtube.com/");
            if (headersJson != null && headersJson.length() > 2) {
                try {
                    org.json.JSONObject h = new org.json.JSONObject(headersJson);
                    java.util.Iterator<String> keys = h.keys();
                    while (keys.hasNext()) {
                        String k = keys.next();
                        c.setRequestProperty(k, h.optString(k));
                    }
                } catch (Exception ignored) { }
            }
            if (body != null) {
                c.setRequestMethod("POST");
                c.setDoOutput(true);
                c.setRequestProperty("Content-Type", "application/json");
                OutputStream os = c.getOutputStream();
                os.write(body.getBytes("UTF-8"));
                os.close();
            }
            int code = c.getResponseCode();
            InputStream in = code < 400
                ? c.getInputStream() : c.getErrorStream();
            if (in != null) {
                ByteArrayOutputStream buf = new ByteArrayOutputStream();
                byte[] chunk = new byte[16384];
                int n;
                while ((n = in.read(chunk)) > 0) buf.write(chunk, 0, n);
                in.close();
                result = buf.toString("UTF-8");
            }
            if (result.length() == 0 && code >= 400) {
                result = "{\"__cfHttpError\":" + code + "}";
            }
        } catch (Exception e) {
            result = "";
        }
        final String b64 = Base64.encodeToString(
            result.getBytes(), Base64.NO_WRAP);
        activity.runOnUiThread(new DeliverRunnable(activity, id, b64));
    }
}
