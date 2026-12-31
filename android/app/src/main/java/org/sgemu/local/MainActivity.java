package org.sgemu.local;

import android.app.Activity;
import android.content.Intent;
import android.content.res.AssetManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class MainActivity extends Activity {
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private final Handler handler = new Handler(Looper.getMainLooper());
    private Button toggleButton;
    private TextView statusView;
    private TextView logsView;
    private boolean pythonReady;
    private String status = "Stopped";

    private final Runnable refreshTask = new Runnable() {
        @Override
        public void run() {
            refreshStatus();
            handler.postDelayed(this, 1200);
        }
    };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        createInterface();
        statusView.setText("Status: Stopped");
        executor.execute(() -> {
            try {
                PythonEngine.ensureStarted(this);
                PyObject module = Python.getInstance().getModule("android_server");
                String currentStatus = module.callAttr("get_status").toString();
                String logs = module.callAttr("get_logs").toString();
                runOnUiThread(() -> {
                    pythonReady = true;
                    updateDisplay(currentStatus, logs);
                });
            } catch (Exception exception) {
                runOnUiThread(() -> {
                    status = "Failed: " + exception.getMessage();
                    statusView.setText("Status: " + status);
                    toggleButton.setEnabled(false);
                });
            }
        });
    }

    private void createInterface() {
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setPadding(20, 24, 20, 16);
        layout.setFocusableInTouchMode(true);
        layout.setFitsSystemWindows(true);

        TextView heading = new TextView(this);
        heading.setText("SGEmu Local Server");
        heading.setTextSize(22);
        layout.addView(heading);

        statusView = new TextView(this);
        statusView.setTextSize(16);
        statusView.setPadding(0, 16, 0, 16);
        layout.addView(statusView);

        toggleButton = new Button(this);
        toggleButton.setText("Start Server");
        toggleButton.setContentDescription("Start or stop the local game server");
        toggleButton.setOnClickListener(this::toggleServer);
        layout.addView(toggleButton);

        TextView logHeading = new TextView(this);
        logHeading.setText("Diagnostic logs");
        logHeading.setTextSize(18);
        logHeading.setPadding(0, 20, 0, 8);
        layout.addView(logHeading);

        logsView = new TextView(this);
        logsView.setTextIsSelectable(true);
        logsView.setTextSize(12);
        logsView.setText("Waiting for server logs.");
        logsView.setGravity(Gravity.START);
        ScrollView scrollView = new ScrollView(this);
        scrollView.addView(logsView);
        layout.addView(
                scrollView,
                new LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT, 0, 1));
        setContentView(layout);
    }

    private void toggleServer(View view) {
        if (!pythonReady) {
            return;
        }
        boolean active = status.equals("Starting") || status.equals("Running")
                || status.equals("Stopping") || status.startsWith("Failed");
        toggleButton.setEnabled(false);
        if (active) {
            status = "Stopping";
            statusView.setText("Status: Stopping");
            Intent intent = new Intent(this, ServerService.class)
                    .setAction(ServerService.ACTION_STOP);
            startService(intent);
        } else {
            status = "Starting";
            statusView.setText("Status: Preparing local data");
            executor.execute(() -> {
                try {
                    copyAssetTree("server", new File(getFilesDir(), "server_data"));
                    runOnUiThread(() -> {
                        Intent intent = new Intent(this, ServerService.class)
                                .setAction(ServerService.ACTION_START);
                        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                            startForegroundService(intent);
                        } else {
                            startService(intent);
                        }
                        status = "Starting";
                        statusView.setText("Status: Starting");
                        toggleButton.setEnabled(true);
                    });
                } catch (IOException exception) {
                    runOnUiThread(() -> {
                        status = "Failed: " + exception.getMessage();
                        statusView.setText("Status: " + status);
                        toggleButton.setEnabled(true);
                    });
                }
            });
        }
    }

    private void copyAssetTree(String assetPath, File destination) throws IOException {
        AssetManager assets = getAssets();
        String[] children = assets.list(assetPath);
        if (children == null || children.length == 0) {
            File parent = destination.getParentFile();
            if (parent != null && !parent.exists() && !parent.mkdirs()) {
                throw new IOException("Unable to create " + parent);
            }
            try (InputStream input = assets.open(assetPath);
                    FileOutputStream output = new FileOutputStream(destination)) {
                byte[] buffer = new byte[8192];
                int count;
                while ((count = input.read(buffer)) != -1) {
                    output.write(buffer, 0, count);
                }
            }
            return;
        }
        if (!destination.exists() && !destination.mkdirs()) {
            throw new IOException("Unable to create " + destination);
        }
        for (String child : children) {
            copyAssetTree(assetPath + "/" + child, new File(destination, child));
        }
    }

    private void refreshStatus() {
        if (!pythonReady) {
            return;
        }
        executor.execute(() -> {
            try {
                PyObject module = Python.getInstance().getModule("android_server");
                String currentStatus = module.callAttr("get_status").toString();
                String logs = module.callAttr("get_logs").toString();
                runOnUiThread(() -> updateDisplay(currentStatus, logs));
            } catch (Exception exception) {
                runOnUiThread(() -> {
                    status = "Failed: " + exception.getMessage();
                    statusView.setText("Status: " + status);
                });
            }
        });
    }

    private void updateDisplay(String currentStatus, String logs) {
        status = currentStatus;
        statusView.setText("Status: " + currentStatus);
        toggleButton.setText(
                currentStatus.equals("Starting") || currentStatus.equals("Running")
                        || currentStatus.equals("Stopping") || currentStatus.startsWith("Failed")
                        ? "Stop Server" : "Start Server");
        toggleButton.setEnabled(pythonReady);
        logsView.setText(logs);
        logsView.setContentDescription("Server diagnostic logs");
    }

    @Override
    protected void onResume() {
        super.onResume();
        handler.post(refreshTask);
    }

    @Override
    protected void onPause() {
        handler.removeCallbacks(refreshTask);
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        executor.shutdown();
        super.onDestroy();
    }
}
