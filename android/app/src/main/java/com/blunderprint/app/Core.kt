package com.blunderprint.app

import android.content.Context
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.util.concurrent.Executors

/**
 * The Python core, called from Kotlin.
 *
 * All Python runs on one thread ("python"). Every suspend function switches to it, so callers can use
 * them from any coroutine. Answers are JSON, parsed by the functions in Json.kt.
 */
object Core {
    private val dispatcher = Executors.newSingleThreadExecutor { Thread(it, "python") }.asCoroutineDispatcher()
    private val scope = CoroutineScope(SupervisorJob() + dispatcher)
    private val main = Handler(Looper.getMainLooper())
    private val module by lazy { Python.getInstance().getModule("blunderprint.mobile") }

    /** Python reports join progress through this (it calls progress.update(done, total)). */
    fun interface Progress {
        fun update(done: Int, total: Int)
    }

    /** Starts Python and the core. Call once, from App.onCreate. */
    fun init(context: Context) {
        if (!Python.isStarted()) Python.start(AndroidPlatform(context.applicationContext))
        val app = context.applicationContext
        scope.launch {
            val state = parseState(module.callAttr("start", app.filesDir.absolutePath, KeystoreSecrets(app)).toString())
            if (state.connected) SyncWorker.schedule(app)
        }
    }

    /** The name shown for this phone: the phone's Settings name, or the maker and model. */
    fun deviceName(context: Context): String {
        val name = Settings.Global.getString(context.contentResolver, Settings.Global.DEVICE_NAME)
        return if (name.isNullOrBlank()) "${Build.MANUFACTURER} ${Build.MODEL}" else name
    }

    suspend fun state(): AppState = parseState(call("state"))

    suspend fun parse(scanned: String): JoinTarget = parseTarget(call("parse", scanned))

    /** Joins the library at [address] with [code]. [onProgress] runs on the main thread. */
    suspend fun join(
        address: String,
        code: String,
        name: String,
        onProgress: (done: Int, total: Int) -> Unit,
    ): JoinResult {
        val progress = Progress { done, total -> main.post { onProgress(done, total) } }
        return parseJoin(call("join", address, code, name, progress))
    }

    suspend fun syncRound(): RoundResult = parseRound(call("sync_round"))

    /** How many changes made on this phone wait to go out. */
    suspend fun pending(): Int = JSONObject(call("changes")).optInt("pending")

    suspend fun syncScreen(refresh: Boolean): SyncScreen = parseScreen(call("sync_screen", refresh))

    suspend fun remove(deviceId: String): SyncScreen = parseScreen(call("remove", deviceId))

    suspend fun stop(): AppState = parseState(call("stop"))

    suspend fun today(): Today = parseToday(call("today"))

    suspend fun tick(taskId: Int, done: Boolean): Today = parseToday(call("tick", taskId, done))

    /** Calls a function of blunderprint.mobile on the Python thread and returns its JSON answer. */
    private suspend fun call(name: String, vararg args: Any?): String = withContext(dispatcher) {
        module.callAttr(name, *args).toString()
    }
}
