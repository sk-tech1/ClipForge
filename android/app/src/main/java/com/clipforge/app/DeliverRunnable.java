package com.clipforge.app;

public class DeliverRunnable implements Runnable {
    private final MainActivity activity;
    private final String id;
    private final String b64;

    DeliverRunnable(MainActivity activity, String id, String b64) {
        this.activity = activity;
        this.id = id;
        this.b64 = b64;
    }

    @Override
    public void run() {
        if (activity.web != null) {
            activity.web.evaluateJavascript(
                "window.__cfFetch&&window.__cfFetch('"
                + id + "','" + b64 + "')", null);
        }
    }
}
