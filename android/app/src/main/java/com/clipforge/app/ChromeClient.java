package com.clipforge.app;

import android.content.Intent;
import android.net.Uri;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebView;

public class ChromeClient extends WebChromeClient {
    private final MainActivity activity;

    ChromeClient(MainActivity activity) {
        this.activity = activity;
    }

    @Override
    public boolean onShowFileChooser(WebView view,
            ValueCallback<Uri[]> callback,
            FileChooserParams params) {
        if (activity.fileCallback != null) {
            activity.fileCallback.onReceiveValue(null);
        }
        activity.fileCallback = callback;
        Intent intent = params.createIntent();
        try {
            activity.startActivityForResult(intent, 42);
        } catch (Exception e) {
            activity.fileCallback = null;
            return false;
        }
        return true;
    }
}
