package com.clipforge.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;

// Keeps auto-captions running in the background: while recognition is
// working the user can switch to another app or keep using ClipForge;
// Android will not kill the job, and progress shows in a notification.
public class AutoCaptionService extends Service {
    private static final String CHANNEL = "clipforge-auto";
    private static final int NOTIF_ID = 77;
    private static volatile String lastText = "Making captions…";

    static void start(Context ctx) {
        try {
            Intent i = new Intent(ctx, AutoCaptionService.class);
            if (Build.VERSION.SDK_INT >= 26) ctx.startForegroundService(i);
            else ctx.startService(i);
        } catch (Exception ignored) { }
    }

    static void stop(Context ctx) {
        try { ctx.stopService(new Intent(ctx, AutoCaptionService.class)); }
        catch (Exception ignored) { }
    }

    static void update(Context ctx, String text) {
        if (text == null || text.equals(lastText)) return;
        lastText = text;
        try {
            NotificationManager nm = (NotificationManager)
                    ctx.getSystemService(NOTIFICATION_SERVICE);
            if (nm != null) nm.notify(NOTIF_ID, build(ctx, text));
        } catch (Exception ignored) { }
    }

    private static Notification build(Context ctx, String text) {
        Notification.Builder b;
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationManager nm = (NotificationManager)
                    ctx.getSystemService(NOTIFICATION_SERVICE);
            if (nm != null && nm.getNotificationChannel(CHANNEL) == null) {
                nm.createNotificationChannel(new NotificationChannel(
                        CHANNEL, "Auto-captions",
                        NotificationManager.IMPORTANCE_LOW));
            }
            b = new Notification.Builder(ctx, CHANNEL);
        } else {
            b = new Notification.Builder(ctx);
        }
        Intent open = new Intent(ctx, MainActivity.class);
        PendingIntent pi = PendingIntent.getActivity(ctx, 0, open,
                PendingIntent.FLAG_UPDATE_CURRENT
                        | PendingIntent.FLAG_IMMUTABLE);
        return b.setSmallIcon(android.R.drawable.ic_dialog_info)
                .setContentTitle("ClipForge auto-captions")
                .setContentText(text)
                .setContentIntent(pi)
                .setOngoing(true)
                .build();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        try {
            if (Build.VERSION.SDK_INT >= 29) {
                startForeground(NOTIF_ID, build(this, lastText),
                        ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
            } else {
                startForeground(NOTIF_ID, build(this, lastText));
            }
        } catch (Exception e) {
            stopSelf();
        }
        return START_NOT_STICKY;
    }

    @Override
    public IBinder onBind(Intent intent) { return null; }
}
