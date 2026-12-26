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
    private var output: ByteArray? = null
    private var vault = false
    private val requestMini = 17401

    override fun configureFlutterEngine(engine: FlutterEngine) {
        super.configureFlutterEngine(engine)
        MethodChannel(engine.dartExecutor.binaryMessenger, "phoenix/mini").setMethodCallHandler { call, result ->
            if (call.method !in listOf("pick", "restoreVault", "saveVault")) {
                result.notImplemented()
            } else if (pending != null || reading) {
                result.error("busy", null, null)
            } else {
                vault = call.method != "pick"
                output = if (call.method == "saveVault") call.arguments as? ByteArray else null
                if (call.method == "saveVault" && (output?.size ?: 0) !in 1..5242880) {
                    output = null
                    result.error("invalid", null, null)
                    return@setMethodCallHandler
                }
                pending = result
                try {
                    startActivityForResult(Intent(if (output == null) Intent.ACTION_OPEN_DOCUMENT else Intent.ACTION_CREATE_DOCUMENT).apply {
                        addCategory(Intent.CATEGORY_OPENABLE)
                        type = if (output == null) "*/*" else "application/octet-stream"
                        if (output != null) putExtra(Intent.EXTRA_TITLE, "phoenix.enc")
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
        val save = output
        output = null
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
                if (save != null) {
                    contentResolver.openOutputStream(uri, "wt")!!.use { it.write(save) }
                    byteArrayOf(1)
                } else contentResolver.openInputStream(uri)?.use { stream ->
                    val buffer = ByteArray(if (vault) 5242881 else 880133)
                    var offset = 0
                    while (offset < buffer.size) {
                        val n = stream.read(buffer, offset, buffer.size - offset)
                        if (n < 0) break
                        if (n == 0) throw java.io.IOException()
                        offset += n
                    }
                    if (if (vault) offset in 1..5242880 else offset == 880132) buffer.copyOf(offset) else null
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
