package org.sgemu.local;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.res.AssetManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputFilter;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.ArrayAdapter;
import android.widget.TextView;
import android.widget.Toast;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class MainActivity extends Activity {
    private static final Object EXPORT_LOCK = new Object();
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private final Handler handler = new Handler(Looper.getMainLooper());
    private Button toggleButton;
    private Button captureButton;
    private TextView statusView;
    private TextView logsView;
    private EditText annotationView;
    private Spinner verbosityView;
    private boolean pythonReady;
    private boolean captureActive;
    private String status = "Stopped";
    private String previousLogs = "";
    private String displayedLogs = "";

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
                boolean capturing = module.callAttr("capture_active").toString().equals("True");
                runOnUiThread(() -> {
                    pythonReady = true;
                    updateDisplay(currentStatus, logs, capturing);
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

        LinearLayout captureRow = new LinearLayout(this);
        captureButton = new Button(this);
        captureButton.setText("Start Capture");
        captureButton.setOnClickListener(v -> toggleCapture());
        captureRow.addView(captureButton);
        verbosityView = new Spinner(this);
        verbosityView.setAdapter(new ArrayAdapter<>(
                this, android.R.layout.simple_spinner_dropdown_item,
                new String[]{"metadata", "fields", "payload"}));
        captureRow.addView(verbosityView);
        layout.addView(captureRow);

        LinearLayout annotationRow = new LinearLayout(this);
        annotationView = new EditText(this);
        annotationView.setSingleLine(true);
        annotationView.setHint("Testing action (no secrets)");
        annotationView.setFilters(new InputFilter[]{new InputFilter.LengthFilter(512)});
        annotationRow.addView(annotationView, new LinearLayout.LayoutParams(0, -2, 1));
        Button annotateButton = new Button(this);
        annotateButton.setText("Annotate");
        annotateButton.setOnClickListener(v -> annotateCapture());
        annotationRow.addView(annotateButton);
        layout.addView(annotationRow);

        LinearLayout exportRow = new LinearLayout(this);
        Button copyButton = new Button(this);
        copyButton.setText("Copy capture");
        copyButton.setOnClickListener(v -> exportCapture(false));
        exportRow.addView(copyButton, new LinearLayout.LayoutParams(0, -2, 1));
        Button shareButton = new Button(this);
        shareButton.setText("Share capture");
        shareButton.setOnClickListener(v -> exportCapture(true));
        exportRow.addView(shareButton, new LinearLayout.LayoutParams(0, -2, 1));
        layout.addView(exportRow);

        Button clearButton = new Button(this);
        clearButton.setText("Clear displayed logs");
        clearButton.setOnClickListener(v -> {
            displayedLogs = "";
            logsView.setText("");
        });
        layout.addView(clearButton);

        TextView logHeading = new TextView(this);
        logHeading.setText("Server logs");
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

    private void toggleCapture() {
        if (!pythonReady) {
            return;
        }
        boolean stopping = captureActive;
        String verbosity = verbosityView.getSelectedItem().toString();
        executor.execute(() -> {
            try {
                PyObject module = Python.getInstance().getModule("android_server");
                if (stopping) {
                    module.callAttr("stop_capture");
                } else {
                    module.callAttr("start_capture", verbosity);
                }
                runOnUiThread(this::refreshStatus);
            } catch (Exception exception) {
                showError(exception);
            }
        });
    }

    private void annotateCapture() {
        if (!pythonReady) {
            return;
        }
        String text = annotationView.getText().toString();
        executor.execute(() -> {
            try {
                boolean recorded = Python.getInstance().getModule("android_server")
                        .callAttr("annotate_capture", text).toString().equals("True");
                runOnUiThread(() -> {
                    if (recorded) {
                        if (annotationView.getText().toString().equals(text)) {
                            annotationView.setText("");
                        }
                        Toast.makeText(this, "Annotation recorded", Toast.LENGTH_SHORT).show();
                    } else {
                        Toast.makeText(
                                this, "Annotation not recorded; capture may be stopped or full",
                                Toast.LENGTH_LONG).show();
                    }
                });
            } catch (Exception exception) {
                showError(exception);
            }
        });
    }

    private void exportCapture(boolean share) {
        if (!pythonReady) {
            return;
        }
        executor.execute(() -> {
            try {
                String json = Python.getInstance().getModule("android_server")
                        .callAttr("export_capture").toString();
                if (!share) {
                    runOnUiThread(() -> {
                        ClipboardManager clipboard = (ClipboardManager)
                                getSystemService(Context.CLIPBOARD_SERVICE);
                        clipboard.setPrimaryClip(ClipData.newPlainText("SGEmu diagnostics", json));
                        Toast.makeText(this, "Capture copied", Toast.LENGTH_SHORT).show();
                    });
                    return;
                }
                String name;
                synchronized (EXPORT_LOCK) {
                    File directory = new File(getCacheDir(), "diagnostics");
                    if (!directory.isDirectory() && !directory.mkdirs()) {
                        throw new IOException("Unable to create diagnostic cache");
                    }
                    File[] files = directory.listFiles();
                    if (files == null) {
                        throw new IOException("Unable to list diagnostic cache");
                    }
                    Arrays.sort(files, (a, b) -> Long.compare(a.lastModified(), b.lastModified()));
                    for (int i = 0; i <= files.length - 4; i++) {
                        if (!files[i].delete()) {
                            throw new IOException("Unable to remove old diagnostic export");
                        }
                    }
                    name = UUID.randomUUID().toString().replace("-", "") + ".json";
                    File file = new File(directory, name);
                    if (!file.createNewFile()) {
                        throw new IOException("Unable to create diagnostic export");
                    }
                    try {
                        try (FileOutputStream output = new FileOutputStream(file)) {
                            output.write(json.getBytes(StandardCharsets.UTF_8));
                        }
                    } catch (IOException exception) {
                        file.delete();
                        throw exception;
                    }
                }
                Uri uri = Uri.parse("content://" + getPackageName()
                        + ".diagnostics/" + name);
                Intent intent = new Intent(Intent.ACTION_SEND)
                        .setType("application/json")
                        .putExtra(Intent.EXTRA_STREAM, uri)
                        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                runOnUiThread(() -> startActivity(Intent.createChooser(intent, "Share capture")));
            } catch (Exception exception) {
                showError(exception);
            }
        });
    }

    private void showError(Exception exception) {
        runOnUiThread(() -> Toast.makeText(this, exception.getMessage(), Toast.LENGTH_LONG).show());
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
                boolean capturing = module.callAttr("capture_active").toString().equals("True");
                runOnUiThread(() -> updateDisplay(currentStatus, logs, capturing));
            } catch (Exception exception) {
                runOnUiThread(() -> {
                    status = "Failed: " + exception.getMessage();
                    statusView.setText("Status: " + status);
                });
            }
        });
    }

    private void updateDisplay(String currentStatus, String logs, boolean capturing) {
        status = currentStatus;
        captureActive = capturing;
        captureButton.setText(capturing ? "Stop Capture" : "Start Capture");
        verbosityView.setEnabled(!capturing);
        statusView.setText("Status: " + currentStatus);
        toggleButton.setText(
                currentStatus.equals("Starting") || currentStatus.equals("Running")
                        || currentStatus.equals("Stopping") || currentStatus.startsWith("Failed")
                        ? "Stop Server" : "Start Server");
        toggleButton.setEnabled(pythonReady);
        int overlap = 0;
        if (logs.startsWith(previousLogs)) {
            overlap = previousLogs.length();
        } else if (!logs.isEmpty()) {
            int position = previousLogs.lastIndexOf(logs.substring(0, Math.min(128, logs.length())));
            if (position >= 0 && logs.startsWith(previousLogs.substring(position))) {
                overlap = previousLogs.length() - position;
            }
        }
        displayedLogs += logs.substring(overlap);
        if (displayedLogs.length() > 24000) {
            displayedLogs = displayedLogs.substring(displayedLogs.length() - 24000);
        }
        previousLogs = logs;
        logsView.setText(displayedLogs);
        logsView.setContentDescription("Server logs");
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
