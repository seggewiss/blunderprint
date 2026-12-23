package com.blunderprint.app

import android.content.Intent
import android.os.Bundle
import android.view.WindowManager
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
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.blunderprint.app.flow.AppFlow
import com.blunderprint.app.flow.BooksScreens
import com.blunderprint.app.flow.DayScreens
import com.blunderprint.app.flow.EndgamesScreens
import com.blunderprint.app.flow.ExerciseScreens
import com.blunderprint.app.flow.GamesScreens
import com.blunderprint.app.flow.OwnScreens
import com.blunderprint.app.flow.PlayScreens
import com.blunderprint.app.flow.ProgressScreens
import com.blunderprint.app.flow.RecordScreens
import com.blunderprint.app.flow.ScanPhotos
import com.blunderprint.app.flow.ScanScreens
import com.blunderprint.app.flow.Screen
import com.blunderprint.app.flow.SyncDialogs
import com.blunderprint.app.flow.SyncScreens
import com.blunderprint.app.flow.TrainScreens
import com.blunderprint.app.ui.BackgroundColor
import com.blunderprint.app.ui.BlunderprintTheme
import com.blunderprint.app.ui.ProgressColor
import kotlinx.coroutines.flow.MutableStateFlow

/** The only activity. It shows the screen that [AppFlow] says, and runs what goes on beside the screens. */
class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent { BlunderprintTheme { App() } }
    }

    /** A tap on the Play notification or the home-screen card while the app is open: that screen is asked for. */
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        when (intent.getStringExtra(EXTRA_OPEN)) {
            OPEN_PLAY -> playRequests.value++
            OPEN_TODAY -> todayRequests.value++
        }
    }

    companion object {
        /** The intent extra that names the screen to open from a notification or the home-screen card, and its values. */
        const val EXTRA_OPEN = "open"
        const val OPEN_PLAY = "play"
        const val OPEN_TODAY = "today"

        /** Counts the taps on the Play notification while the app is open; each one opens the Play screen. */
        val playRequests = MutableStateFlow(0)

        /** Counts the taps on the home-screen card while the app is open; each one opens Today. */
        val todayRequests = MutableStateFlow(0)
    }

    @Composable
    private fun App() {
        val scope = rememberCoroutineScope()
        val app = remember { AppFlow(this@MainActivity, scope) }
        Loading(app)
        Following(app)
        Requests(app)
        KeepScreenOn(app)
        Box(Modifier.fillMaxSize().background(BackgroundColor)) {
            CurrentScreen(app)
            BackHandler(enabled = app.goesBack) { app.back() }
            ScanPhotos(app)
            SyncDialogs(app)
        }
    }

    /** The screen shown: each area shows its own. */
    @Composable
    private fun CurrentScreen(app: AppFlow) {
        when (app.screen) {
            null -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                CircularProgressIndicator(color = ProgressColor)
            }
            Screen.JOIN, Screen.TYPE, Screen.DOWNLOADING, Screen.SYNC -> SyncScreens(app)
            Screen.TODAY, Screen.PLAN -> DayScreens(app)
            Screen.TRAIN, Screen.DRILL, Screen.PUZZLES, Screen.DONE -> TrainScreens(app)
            Screen.ENDGAMES -> EndgamesScreens(app)
            Screen.OWN -> OwnScreens(app)
            Screen.GAMES, Screen.GAME -> GamesScreens(app)
            Screen.PROGRESS, Screen.REVIEW -> ProgressScreens(app)
            Screen.BOOKS, Screen.BOOK -> BooksScreens(app)
            Screen.SCAN, Screen.FIX -> ScanScreens(app)
            Screen.EXERCISE, Screen.SETUP -> ExerciseScreens(app)
            Screen.PLAY -> PlayScreens(app)
            Screen.RECORD -> RecordScreens(app)
        }
    }

    /** The app's start, the load of a screen that opens, and the round when the app comes back to the front. */
    @Composable
    private fun Loading(app: AppFlow) {
        val onPlay = remember { intent?.getStringExtra(EXTRA_OPEN) == OPEN_PLAY }
        LaunchedEffect(Unit) { app.start(onPlay) }
        LaunchedEffect(app.screen) { app.load() }
        val lifecycle = LocalLifecycleOwner.current.lifecycle
        DisposableEffect(lifecycle) {
            val observer = LifecycleEventObserver { _, event ->
                if (event == Lifecycle.Event.ON_RESUME) {
                    app.launch { app.resume() }
                    app.launch { if (app.play.lichess?.waiting == true) app.play.pollLichess() }
                }
            }
            lifecycle.addObserver(observer)
            onDispose { lifecycle.removeObserver(observer) }
        }
    }

    /** What follows by itself: the Pegasus and the open board, the core's own moves, a running game and the sign-in. */
    @Composable
    private fun Following(app: AppFlow) {
        val boardTick by Pegasus.changes.collectAsState()
        LaunchedEffect(boardTick) { app.board.changed() }
        LaunchedEffect(app.exercises.setup?.done) { app.exercises.finishSetup() }
        val shown = app.board.shown
        LaunchedEffect(shown) { app.board.send(shown) }
        DisposableEffect(Unit) {
            Pegasus.onMove = { uci -> app.board.move(uci) }
            onDispose { Pegasus.onMove = null }
        }

        LaunchedEffect(app.play.lichess?.waiting == true) { app.play.awaitLichess() }
        LaunchedEffect(app.screen) { if (app.screen == Screen.PLAY) app.play.poll() }

        // An answer that says "then": the core's next move comes after its delay.
        LaunchedEffect(app.train.drill) { app.train.continueDrill() }
        LaunchedEffect(app.train.puzzle) { app.train.continuePuzzle() }
        LaunchedEffect(app.endgames.view) { app.endgames.continueLine() }
        LaunchedEffect(app.own.view) { app.own.continueLine() }
    }

    /** The taps on the Play notification and the home-screen card while the app is open. */
    @Composable
    private fun Requests(app: AppFlow) {
        val play by playRequests.collectAsState()
        val seenPlay = remember { playRequests.value }
        LaunchedEffect(play) { if (play != seenPlay && app.screen != null) app.screen = Screen.PLAY }
        val today by todayRequests.collectAsState()
        val seenToday = remember { todayRequests.value }
        LaunchedEffect(today) { if (today != seenToday && app.screen != null) app.screen = Screen.TODAY }
    }

    /** The screen stays on during a drill, puzzle, endgame or exercise, an analysis and a running game. */
    @Composable
    private fun KeepScreenOn(app: AppFlow) {
        val keepOn = when (app.screen) {
            Screen.OWN, Screen.DRILL, Screen.PUZZLES, Screen.ENDGAMES -> true
            Screen.PLAY -> app.play.view?.state == "playing" || app.games.progress != null
            else -> app.games.progress != null
        }
        DisposableEffect(keepOn) {
            if (keepOn) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            onDispose { window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) }
        }
    }
}
