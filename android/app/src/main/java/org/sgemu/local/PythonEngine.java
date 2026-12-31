package org.sgemu.local;

import android.content.Context;

import com.chaquo.python.AndroidPlatform;
import com.chaquo.python.Python;

final class PythonEngine {
    private PythonEngine() {}

    static synchronized Python ensureStarted(Context context) {
        if (!Python.isStarted()) {
            Python.start(new AndroidPlatform(context.getApplicationContext()));
        }
        return Python.getInstance();
    }
}
