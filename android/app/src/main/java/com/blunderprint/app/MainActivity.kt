package com.blunderprint.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.blunderprint.app.SyncScreen as SyncState
import com.blunderprint.app.ui.BackgroundColor
import com.blunderprint.app.ui.BlunderprintTheme
import com.blunderprint.app.ui.ConfirmDialog
import com.blunderprint.app.ui.DownloadScreen
import com.blunderprint.app.ui.JoinScreen
import com.blunderprint.app.ui.JoinVariant
import com.blunderprint.app.ui.ProgressColor
import com.blunderprint.app.ui.SyncScreen
import com.blunderprint.app.ui.TodayScreen
import com.blunderprint.app.ui.TypeScreen
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.codescanner.GmsBarcodeScannerOptions
import com.google.mlkit.vision.codescanner.GmsBarcodeScanning
import kotlinx.coroutines.launch

/** The screens of the phone app. */
private enum class Screen { JOIN, TYPE, DOWNLOADING, TODAY, SYNC }

/** The message shown when the code scanner can't start. */
private const val SCANNER_FAILED = "The code scanner didn't start. Type the address and code instead."

/** The only activity. It holds the screen state and calls the Python core through [Core]. */
class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent { BlunderprintTheme { App() } }
    }

    /** The whole app: picks the screen and runs the actions behind it. */
    @Composable
    private fun App() {
        val scope = rememberCoroutineScope()
        val lifecycle = LocalLifecycleOwner.current.lifecycle
        // null until the first load has said which screen to show
        var screen by remember { mutableStateOf<Screen?>(null) }
        var joinVariant by remember { mutableStateOf(JoinVariant.FIRST) }
        var joinError by remember { mutableStateOf<String?>(null) }
        var done by remember { mutableIntStateOf(0) }
        var total by remember { mutableIntStateOf(0) }
        var today by remember { mutableStateOf<Today?>(null) }
        var syncState by remember { mutableStateOf<SyncState?>(null) }
        var removing by remember { mutableStateOf<Device?>(null) }
        var confirmStop by remember { mutableStateOf(false) }

        // One sync round. If the backend dropped this phone, show the removed join screen and return false.
        suspend fun syncRound(): Boolean {
            if (Core.syncRound().state != "removed") return true
            joinVariant = JoinVariant.REMOVED
            screen = Screen.JOIN
            return false
        }

        // Joins the backend; on failure goes back to [from] with the error shown there.
        suspend fun join(address: String, code: String, from: Screen) {
            joinError = null
            screen = Screen.DOWNLOADING
            done = 0
            total = 0
            val result = Core.join(address, code, Core.deviceName(this@MainActivity)) { shownDone, shownTotal ->
                done = shownDone
                total = shownTotal
            }
            if (result.ok) {
                SyncWorker.schedule(this@MainActivity)
                screen = Screen.TODAY
            } else {
                joinError = result.problem?.text ?: "Couldn't connect. Try again."
                screen = from
            }
        }

        // Runs when the app comes back to the front: one sync round, then reloads the open screen.
        suspend fun resume() {
            if (screen == null || !Core.state().connected) return
            if (!syncRound()) return
            when (screen) {
                Screen.TODAY -> today = Core.today()
                Screen.SYNC -> syncState = Core.syncScreen(false)
                else -> Unit
            }
        }

        // Opens the code scanner; a scanned code goes straight to joining.
        fun scan() {
            joinError = null
            val options = GmsBarcodeScannerOptions.Builder()
                .setBarcodeFormats(Barcode.FORMAT_QR_CODE)
                .build()
            GmsBarcodeScanning.getClient(this@MainActivity, options)
                .startScan()
                .addOnSuccessListener { barcode ->
                    scope.launch {
                        val target = Core.parse(barcode.rawValue ?: "")
                        val problem = target.problem
                        if (problem != null) {
                            joinError = problem.text
                        } else {
                            join(target.address, target.code, Screen.JOIN)
                        }
                    }
                }
                .addOnCanceledListener { }
                .addOnFailureListener { joinError = SCANNER_FAILED }
        }

        // Ticking a task saves it and asks for a sync soon.
        fun tick(id: Int, isDone: Boolean) {
            scope.launch {
                today = Core.tick(id, isDone)
                SyncWorker.soon(this@MainActivity)
            }
        }

        // "Sync now" or "Try now" on the Sync screen.
        fun syncNow() {
            scope.launch {
                if (syncRound()) {
                    syncState = Core.syncScreen(true)
                }
            }
        }

        LaunchedEffect(Unit) {
            val state = Core.state()
            if (state.connected) {
                screen = Screen.TODAY
                if (syncRound()) today = Core.today()  // a round each time the app opens
            } else {
                joinVariant = when {
                    state.removed -> JoinVariant.REMOVED
                    state.stopped -> JoinVariant.STOPPED
                    else -> JoinVariant.FIRST
                }
                screen = Screen.JOIN
            }
        }

        // Loads the data of the screen that is shown.
        LaunchedEffect(screen) {
            when (screen) {
                Screen.TODAY -> today = Core.today()
                Screen.SYNC -> {
                    syncState = Core.syncScreen(false)  // at once, from what's here
                    syncState = Core.syncScreen(true)   // then with the backend's devices and numbers
                }
                else -> Unit
            }
        }

        DisposableEffect(lifecycle) {
            val observer = LifecycleEventObserver { _, event ->
                if (event == Lifecycle.Event.ON_RESUME) {
                    scope.launch { resume() }
                }
            }
            lifecycle.addObserver(observer)
            onDispose { lifecycle.removeObserver(observer) }
        }

        Box(Modifier.fillMaxSize().background(BackgroundColor)) {
            when (screen) {
                null -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(color = ProgressColor)
                }
                Screen.JOIN -> JoinScreen(
                    variant = joinVariant,
                    error = joinError,
                    onScan = { scan() },
                    onType = {
                        joinError = null
                        screen = Screen.TYPE
                    },
                )
                Screen.TYPE -> TypeScreen(
                    error = joinError,
                    onBack = {
                        joinError = null
                        screen = Screen.JOIN
                    },
                    onConnect = { address, code -> scope.launch { join(address, code, Screen.TYPE) } },
                )
                Screen.DOWNLOADING -> DownloadScreen(done = done, total = total)
                Screen.TODAY -> TodayScreen(
                    today = today,
                    onTick = { id, isDone -> tick(id, isDone) },
                    onSettings = { screen = Screen.SYNC },
                )
                Screen.SYNC -> SyncScreen(
                    screen = syncState,
                    onBack = { screen = Screen.TODAY },
                    onSyncNow = { syncNow() },
                    onRemove = { removing = it },
                    onStop = { confirmStop = true },
                )
            }

            BackHandler(enabled = screen == Screen.TYPE || screen == Screen.SYNC) {
                if (screen == Screen.TYPE) joinError = null
                screen = if (screen == Screen.TYPE) Screen.JOIN else Screen.TODAY
            }

            removing?.let { device ->
                ConfirmDialog(
                    title = "Remove ${device.name}?",
                    text = "It stops syncing at once. What's on it stays on it, and your library here and on your " +
                        "backend stays as it is. To add it again, use Add a device… on your PC.",
                    confirm = "Remove",
                    onConfirm = {
                        removing = null
                        scope.launch { syncState = Core.remove(device.id) }
                    },
                    onDismiss = { removing = null },
                )
            }

            if (confirmStop) {
                ConfirmDialog(
                    title = "Stop syncing on this phone?",
                    text = "What's on this phone stays, and your backend and your PC keep everything. " +
                        "New games and your PC's changes stop coming to this phone.",
                    confirm = "Stop syncing",
                    onConfirm = {
                        confirmStop = false
                        scope.launch {
                            Core.stop()
                            SyncWorker.cancel(this@MainActivity)
                            joinVariant = JoinVariant.STOPPED
                            screen = Screen.JOIN
                        }
                    },
                    onDismiss = { confirmStop = false },
                )
            }
        }
    }
}
