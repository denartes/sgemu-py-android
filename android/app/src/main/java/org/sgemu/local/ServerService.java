package org.sgemu.local;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.os.Build;
import android.os.IBinder;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;

import java.io.File;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class ServerService extends Service {
    static final String ACTION_START = "org.sgemu.local.START";
    static final String ACTION_STOP = "org.sgemu.local.STOP";
    private static final String CHANNEL_ID = "sgemu_server";
    private static final int NOTIFICATION_ID = 1;

    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private final Handler mainHandler = new Handler(Looper.getMainLooper());

    @Override
    public void onCreate() {
        super.onCreate();
        createNotificationChannel();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String action = intent == null ? ACTION_START : intent.getAction();
        if (ACTION_STOP.equals(action)) {
            executor.execute(() -> {
                callServer("stop_server");
                mainHandler.post(() -> {
                    if (stopSelfResult(startId)) {
                        stopForeground(STOP_FOREGROUND_REMOVE);
                    }
                });
            });
            return START_NOT_STICKY;
        }

        startForeground(NOTIFICATION_ID, notification("Starting local server"));
        executor.execute(() -> startServer());
        return START_STICKY;
    }

    private void startServer() {
        try {
            Python python = PythonEngine.ensureStarted(this);
            PyObject module = python.getModule("android_server");
            File dataDir = new File(getFilesDir(), "server_data");
            File database = new File(getFilesDir(), "sgemu.sqlite3");
            module.callAttr("start_server", dataDir.getAbsolutePath(), database.getAbsolutePath());
            NotificationManager manager = getSystemService(NotificationManager.class);
            if (manager != null) {
                manager.notify(NOTIFICATION_ID, notification("Local server is starting"));
            }
        } catch (Exception exception) {
            Log.e("SGEmu", "Unable to start embedded server", exception);
        }
    }

    private void callServer(String method) {
        try {
            Python python = PythonEngine.ensureStarted(this);
            python.getModule("android_server").callAttr(method);
        } catch (Exception exception) {
            Log.e("SGEmu", "Unable to " + method, exception);
        }
    }

    private void createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel channel = new NotificationChannel(
                    CHANNEL_ID, "SGEmu local server", NotificationManager.IMPORTANCE_LOW);
            NotificationManager manager = getSystemService(NotificationManager.class);
            if (manager != null) {
                manager.createNotificationChannel(channel);
            }
        }
    }

    private Notification notification(String text) {
        Notification.Builder builder = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                ? new Notification.Builder(this, CHANNEL_ID)
                : new Notification.Builder(this);
        return builder.setSmallIcon(android.R.drawable.stat_notify_sync)
                .setContentTitle("SGEmu Local")
                .setContentText(text)
                .setOngoing(true)
                .build();
    }

    @Override
    public void onDestroy() {
        executor.execute(() -> callServer("stop_server"));
        executor.shutdown();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
