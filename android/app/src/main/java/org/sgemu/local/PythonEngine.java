package org.sgemu.local;

import android.content.Context;

import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

final class PythonEngine {
    private PythonEngine() {}

    static synchronized Python ensureStarted(Context context) {
        if (!Python.isStarted()) {
            Python.start(new AndroidPlatform(context.getApplicationContext()));
        }
        return Python.getInstance();
    }
}
