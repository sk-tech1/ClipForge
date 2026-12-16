package com.clipforge.app;

import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;

// Tiny localhost file server so a natively-made clip can be loaded back
// into the WebView <video> with CORS headers (canvas stays untainted,
// so captions can be burned in). Serves only the app cache clip file.
public class LocalServer {
    private static LocalServer instance;
    private ServerSocket socket;
    private File file;
    private int port = -1;

    static synchronized LocalServer get() {
        if (instance == null) instance = new LocalServer();
        return instance;
    }

    synchronized int serve(File f) {
        file = f;
        if (port > 0) return port;
        try {
            socket = new ServerSocket(0, 5,
                    java.net.InetAddress.getByName("127.0.0.1"));
            port = socket.getLocalPort();
            Thread t = new Thread(() -> loop());
            t.setDaemon(true);
            t.start();
        } catch (Exception e) {
            port = -1;
        }
        return port;
    }

    private void loop() {
        while (true) {
            try {
                final Socket s = socket.accept();
                Thread t = new Thread(() -> handle(s));
                t.setDaemon(true);
                t.start();
            } catch (Exception e) {
                return;
            }
        }
    }

    private void handle(Socket s) {
        try {
            InputStream in = s.getInputStream();
            StringBuilder head = new StringBuilder();
            int c;
            while ((c = in.read()) != -1) {
                head.append((char) c);
                if (head.toString().endsWith("\r\n\r\n")) break;
                if (head.length() > 8192) break;
            }
            File f = file;
            OutputStream out = s.getOutputStream();
            if (f == null || !f.exists()) {
                out.write(("HTTP/1.1 404 Not Found\r\n"
                        + "Access-Control-Allow-Origin: *\r\n\r\n")
                        .getBytes(StandardCharsets.UTF_8));
                s.close();
                return;
            }
            long len = f.length();
            long start = 0, end = len - 1;
            for (String line : head.toString().split("\r\n")) {
                if (line.toLowerCase().startsWith("range:")) {
                    String r = line.substring(6).trim().replace("bytes=", "");
                    String[] parts = r.split("-", -1);
                    try {
                        if (!parts[0].isEmpty()) start = Long.parseLong(parts[0]);
                        if (parts.length > 1 && !parts[1].isEmpty())
                            end = Long.parseLong(parts[1]);
                    } catch (Exception ignored) { }
                }
            }
            if (end >= len) end = len - 1;
            long count = end - start + 1;
            String mime = f.getName().endsWith(".webm")
                    ? "video/webm" : "video/mp4";
            String resp = "HTTP/1.1 " + (start > 0 || end < len - 1
                    ? "206 Partial Content" : "200 OK") + "\r\n"
                    + "Content-Type: " + mime + "\r\n"
                    + "Content-Length: " + count + "\r\n"
                    + "Content-Range: bytes " + start + "-" + end + "/" + len + "\r\n"
                    + "Accept-Ranges: bytes\r\n"
                    + "Access-Control-Allow-Origin: *\r\n"
                    + "Connection: close\r\n\r\n";
            out.write(resp.getBytes(StandardCharsets.UTF_8));
            FileInputStream fis = new FileInputStream(f);
            fis.skip(start);
            byte[] buf = new byte[65536];
            long left = count;
            int n;
            while (left > 0 && (n = fis.read(buf, 0,
                    (int) Math.min(buf.length, left))) > 0) {
                out.write(buf, 0, n);
                left -= n;
            }
            fis.close();
            out.flush();
            s.close();
        } catch (Exception ignored) {
            try { s.close(); } catch (Exception e2) { }
        }
    }
}
