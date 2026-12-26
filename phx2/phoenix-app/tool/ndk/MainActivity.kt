package org.phoenixapp.phoenix_app

import android.app.Activity
import android.content.Intent
import android.os.Handler
import android.os.Looper
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.util.concurrent.Executors

class MainActivity : FlutterActivity() {
    private val reader = Executors.newSingleThreadExecutor()
    private val ui = Handler(Looper.getMainLooper())
    private var pending: MethodChannel.Result? = null
    private var reading = false
    private val requestMini = 17401

    override fun configureFlutterEngine(engine: FlutterEngine) {
        super.configureFlutterEngine(engine)
        MethodChannel(engine.dartExecutor.binaryMessenger, "phoenix/mini").setMethodCallHandler { call, result ->
            if (call.method != "pick") {
                result.notImplemented()
            } else if (pending != null || reading) {
                result.error("busy", null, null)
            } else {
                pending = result
                try {
                    startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                        addCategory(Intent.CATEGORY_OPENABLE)
                        type = "*/*"
                        putExtra(Intent.EXTRA_LOCAL_ONLY, true)
                    }, requestMini)
                } catch (_: Exception) {
                    pending = null
                    result.error("picker", null, null)
                }
            }
        }
    }

    override fun onActivityResult(code: Int, status: Int, data: Intent?) {
        if (code != requestMini) {
            super.onActivityResult(code, status, data)
            return
        }
        val result = pending ?: return
        if (reading) return
        val uri = data?.data
        if (status != Activity.RESULT_OK || uri == null || uri.scheme != "content") {
            pending = null
            result.success(null)
            return
        }
        reading = true
        val timeout = Runnable {
            if (pending === result) {
                pending = null
                result.error("timeout", null, null)
            }
        }
        ui.postDelayed(timeout, 10000)
        reader.execute {
            // Read one extra byte to catch oversized or misleading providers.
            val bytes = try {
                contentResolver.openInputStream(uri)?.use { stream ->
                    val buffer = ByteArray(880133)
                    var offset = 0
                    while (offset < buffer.size) {
                        val n = stream.read(buffer, offset, buffer.size - offset)
                        if (n < 0) break
                        if (n == 0) throw java.io.IOException()
                        offset += n
                    }
                    if (offset == 880132) buffer.copyOf(offset) else null
                }
            } catch (_: Exception) { null }
            ui.post {
                ui.removeCallbacks(timeout)
                reading = false
                if (pending === result) {
                    pending = null
                    if (bytes == null) result.error("invalid", null, null)
                    else result.success(bytes)
                }
            }
        }
    }

    override fun onDestroy() {
        pending = null
        reader.shutdownNow()
        super.onDestroy()
    }
}
