package com.clipforge.app;

import android.widget.Toast;

public class ToastRunnable implements Runnable {
    private final MainActivity activity;
    private final String message;

    ToastRunnable(MainActivity activity, String message) {
        this.activity = activity;
        this.message = message;
    }

    public void run() {
        Toast.makeText(activity, message, Toast.LENGTH_LONG).show();
    }
}
