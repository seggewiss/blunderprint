package com.blunderprint.app.flow

import androidx.activity.ComponentActivity
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.blunderprint.app.Core
import com.blunderprint.app.Pegasus
import com.blunderprint.app.SyncWorker
import com.blunderprint.app.TodayWidget
import com.blunderprint.app.ui.JoinVariant
import com.blunderprint.app.ui.Place
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch

/** The screens of the phone app. */
enum class Screen {
    JOIN, TYPE, DOWNLOADING, TODAY, SYNC, TRAIN, DRILL, PUZZLES, ENDGAMES, DONE, GAMES, GAME, PROGRESS, REVIEW, PLAN, PLAY,
    BOOKS, BOOK, SCAN, FIX, EXERCISE, SETUP, RECORD, OWN,
}

/**
 * The app's state: which screen shows, and one flow per area. A flow holds what its screens show, runs the actions
 * behind them through [Core], and hands both to the screens in its *Screens function. What concerns every area is here:
 * loading the screen that opens, Android's back, and what follows an answer.
 */
class AppFlow(val activity: ComponentActivity, private val scope: CoroutineScope) {
    /** The screen shown; null until the first load has said which one. */
    var screen by mutableStateOf<Screen?>(null)

    val sync = SyncFlow(this)
    val day = DayFlow(this)
    val train = TrainFlow(this)
    val endgames = EndgamesFlow(this)
    val own = OwnFlow(this)
    val games = GamesFlow(this)
    val progress = ProgressFlow(this)
    val books = BooksFlow(this)
    val scan = ScanFlow(this)
    val exercises = ExerciseFlow(this)
    val board = BoardFlow(this)
    val play = PlayFlow(this)
    val record = RecordFlow(this)

    /** Runs an action of a screen. */
    fun launch(action: suspend () -> Unit) {
        scope.launch { action() }
    }

    /** Opens a place of the bar at the bottom. */
    fun open(place: Place) {
        screen = when (place) {
            Place.TODAY -> Screen.TODAY
            Place.TRAIN -> Screen.TRAIN
            Place.GAMES -> Screen.GAMES
            Place.PROGRESS -> Screen.PROGRESS
            Place.PLAN -> Screen.PLAN
        }
    }

    /**
     * An answer, attempt or finished session is written to the phone's log: a sync round soon. The home-screen card
     * shows the drill's count and the tasks, so it is asked to update too.
     */
    fun answered() {
        SyncWorker.soon(activity)
        TodayWidget.refresh(activity)
    }

    /** The app opens: on Play from its notification ([onPlay]), on Today, or on the join screen without a library. */
    suspend fun start(onPlay: Boolean) {
        // The board connects again when the app starts, unless it went to Chess.com (then its banner comes back).
        if (Pegasus.handedOff(activity)) board.handoff = Core.eboardHandoff(true)
        Pegasus.autoConnect(activity)
        val state = Core.state()
        if (state.connected) {
            screen = if (onPlay) Screen.PLAY else Screen.TODAY
            if (sync.round()) day.loadToday()  // a round each time the app opens
        } else {
            sync.variant = when {
                state.removed -> JoinVariant.REMOVED
                state.stopped -> JoinVariant.STOPPED
                else -> JoinVariant.FIRST
            }
            screen = Screen.JOIN
        }
    }

    /** The app comes back to the front: one sync round, then the open screen is read again. */
    suspend fun resume() {
        if (screen == null || !Core.state().connected) return
        if (!sync.round()) return
        when (screen) {
            Screen.TODAY -> day.loadToday()
            Screen.SYNC -> sync.state = Core.syncScreen(false)
            Screen.GAMES -> games.reload()
            Screen.PLAN -> day.loadPlan()
            Screen.PROGRESS -> progress.reload()
            else -> Unit
        }
    }

    /** Loads the data of the screen that opened. */
    suspend fun load() {
        when (screen) {
            Screen.TODAY -> day.loadToday()
            Screen.TRAIN -> train.menu = Core.trainScreen()
            Screen.PUZZLES -> train.puzzleSetup = Core.puzzlesScreen()
            Screen.ENDGAMES -> endgames.reload()
            Screen.SYNC -> sync.load()
            Screen.PLAY -> play.setup = Core.playScreen()
            Screen.GAMES -> games.reload()
            Screen.PLAN -> day.loadPlan()
            Screen.PROGRESS -> progress.reload()
            Screen.BOOKS -> books.list = Core.booksScreen()
            else -> Unit
        }
    }

    /** Whether Android's back stays in the app. On the others it leaves it. */
    val goesBack: Boolean
        get() = when (screen) {
            null, Screen.JOIN, Screen.DOWNLOADING, Screen.TODAY -> false
            else -> true
        }

    /** Android's back: the same as the button at the top of the screen. */
    fun back() {
        when (screen) {
            null, Screen.JOIN, Screen.DOWNLOADING, Screen.TODAY -> Unit
            Screen.TYPE -> sync.leaveTyping()
            Screen.SYNC, Screen.TRAIN, Screen.GAMES, Screen.PROGRESS, Screen.PLAN -> screen = Screen.TODAY
            Screen.DRILL -> launch { train.leaveDrill() }
            Screen.PUZZLES -> if (train.puzzle == null) train.leavePuzzleSetup() else launch { train.endPuzzles() }
            Screen.ENDGAMES -> if (endgames.view == null) screen = Screen.TRAIN else launch { endgames.leave() }
            Screen.DONE -> train.backToToday()
            Screen.OWN -> launch { own.show(Core.ownBack()) }
            Screen.GAME -> games.close()
            Screen.REVIEW -> screen = Screen.PROGRESS
            Screen.BOOKS -> screen = Screen.TRAIN
            Screen.BOOK -> screen = Screen.BOOKS
            Screen.SCAN -> launch { scan.leave() }
            Screen.FIX -> launch { scan.backToPage() }
            Screen.EXERCISE -> launch { exercises.leave() }
            Screen.SETUP -> launch { exercises.leaveSetup() }
            Screen.PLAY -> screen = play.back
            Screen.RECORD -> launch { record.leave() }
        }
    }
}
