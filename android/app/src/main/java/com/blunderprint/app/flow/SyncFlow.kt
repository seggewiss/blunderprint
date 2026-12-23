package com.blunderprint.app.flow

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.blunderprint.app.AnalysisSettings
import com.blunderprint.app.AnalysisWorker
import com.blunderprint.app.Core
import com.blunderprint.app.Device
import com.blunderprint.app.SyncWorker
import com.blunderprint.app.ui.ConfirmDialog
import com.blunderprint.app.ui.DownloadScreen
import com.blunderprint.app.ui.JoinScreen
import com.blunderprint.app.ui.JoinVariant
import com.blunderprint.app.ui.SyncScreen
import com.blunderprint.app.ui.TypeScreen
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.codescanner.GmsBarcodeScannerOptions
import com.google.mlkit.vision.codescanner.GmsBarcodeScanning
import com.blunderprint.app.SyncScreen as SyncState

/** The message shown when the code scanner can't start. */
private const val SCANNER_FAILED = "The code scanner didn't start. Type the address and code instead."

/** Joining a library, the sync, and the Settings screen. */
class SyncFlow(private val app: AppFlow) {
    var variant by mutableStateOf(JoinVariant.FIRST)
    var joinError by mutableStateOf<String?>(null)
    var done by mutableIntStateOf(0)   // the first download's progress
    var total by mutableIntStateOf(0)

    var state by mutableStateOf<SyncState?>(null)
    var analysis by mutableStateOf<AnalysisSettings?>(null)
    var removing by mutableStateOf<Device?>(null)
    var confirmStop by mutableStateOf(false)

    /** One sync round. If the backend dropped this phone, it shows the removed join screen and returns false. */
    suspend fun round(): Boolean {
        val round = Core.syncRound()
        if (round.newGames > 0) AnalysisWorker.scheduleIfEnabled(app.activity)
        if (round.state != "removed") return true
        variant = JoinVariant.REMOVED
        app.screen = Screen.JOIN
        return false
    }

    /** Joins the backend; on failure it goes back to [from] with the error shown there. */
    suspend fun join(address: String, code: String, from: Screen) {
        joinError = null
        app.screen = Screen.DOWNLOADING
        done = 0
        total = 0
        val result = Core.join(address, code, Core.deviceName(app.activity)) { shownDone, shownTotal ->
            done = shownDone
            total = shownTotal
        }
        if (result.ok) {
            SyncWorker.schedule(app.activity)
            app.screen = Screen.TODAY
        } else {
            joinError = result.problem?.text ?: "Couldn't connect. Try again."
            app.screen = from
        }
    }

    /** Opens the code scanner; a scanned code goes straight to joining. */
    fun scanCode() {
        joinError = null
        val options = GmsBarcodeScannerOptions.Builder()
            .setBarcodeFormats(Barcode.FORMAT_QR_CODE)
            .build()
        GmsBarcodeScanning.getClient(app.activity, options)
            .startScan()
            .addOnSuccessListener { barcode ->
                app.launch {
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

    fun openTyping() {
        joinError = null
        app.screen = Screen.TYPE
    }

    fun leaveTyping() {
        joinError = null
        app.screen = Screen.JOIN
    }

    /** Loads the Settings screen: at once from what's here, then with the backend's devices and numbers. */
    suspend fun load() {
        state = Core.syncScreen(false)
        state = Core.syncScreen(true)
        analysis = Core.analysisSettings()
        app.board.settings = Core.eboardSettings()
        app.play.lichess = Core.lichessSettings()
    }

    /** "Sync now" or "Try now". */
    suspend fun syncNow() {
        if (round()) state = Core.syncScreen(true)
    }

    /** The Analysis switch: the setting is saved, and the background analysis is scheduled or cancelled with it. */
    suspend fun setAnalysis(on: Boolean) {
        analysis = Core.analysisEnable(on)
        if (on) AnalysisWorker.schedule(app.activity) else AnalysisWorker.cancel(app.activity)
    }

    suspend fun stop() {
        Core.stop()
        SyncWorker.cancel(app.activity)
        variant = JoinVariant.STOPPED
        app.screen = Screen.JOIN
    }
}

@Composable
fun SyncScreens(app: AppFlow) {
    val sync = app.sync
    when (app.screen) {
        Screen.JOIN -> JoinScreen(
            variant = sync.variant,
            error = sync.joinError,
            onScan = { sync.scanCode() },
            onType = { sync.openTyping() },
        )
        Screen.TYPE -> TypeScreen(
            error = sync.joinError,
            onBack = { app.back() },
            onConnect = { address, code -> app.launch { sync.join(address, code, Screen.TYPE) } },
        )
        Screen.DOWNLOADING -> DownloadScreen(done = sync.done, total = sync.total)
        Screen.SYNC -> SyncScreen(
            screen = sync.state,
            analysis = sync.analysis,
            onBack = { app.back() },
            onSyncNow = { app.launch { sync.syncNow() } },
            onRemove = { sync.removing = it },
            onStop = { sync.confirmStop = true },
            onAnalysis = { on -> app.launch { sync.setAnalysis(on) } },
            eboard = app.board.settings,
            lichess = app.play.lichess,
            lichessError = app.play.lichessError,
            onBoard = { id -> app.board.button(id) },
            onLichess = { id -> app.launch { app.play.lichessButton(id) } },
        )
        else -> Unit
    }
}

/** The questions before a device is removed and before this phone stops syncing. */
@Composable
fun SyncDialogs(app: AppFlow) {
    val sync = app.sync
    sync.removing?.let { device ->
        ConfirmDialog(
            title = "Remove ${device.name}?",
            text = "It stops syncing at once. What's on it stays on it, and your library here and on your " +
                "backend stays as it is. To add it again, use Add a device… on your PC.",
            confirm = "Remove",
            onConfirm = {
                sync.removing = null
                app.launch { sync.state = Core.remove(device.id) }
            },
            onDismiss = { sync.removing = null },
        )
    }
    if (sync.confirmStop) {
        ConfirmDialog(
            title = "Stop syncing on this phone?",
            text = "What's on this phone stays, and your backend and your PC keep everything. " +
                "New games and your PC's changes stop coming to this phone.",
            confirm = "Stop syncing",
            onConfirm = {
                sync.confirmStop = false
                app.launch { sync.stop() }
            },
            onDismiss = { sync.confirmStop = false },
        )
    }
}
