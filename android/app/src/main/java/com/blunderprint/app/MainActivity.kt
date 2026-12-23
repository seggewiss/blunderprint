package com.blunderprint.app

import android.content.Intent
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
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
import androidx.core.content.FileProvider
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.blunderprint.app.SyncScreen as SyncState
import com.blunderprint.app.ui.BackgroundColor
import com.blunderprint.app.ui.BlunderprintTheme
import com.blunderprint.app.ui.BookScreen
import com.blunderprint.app.ui.BooksScreen
import com.blunderprint.app.ui.CoachReviewScreen
import com.blunderprint.app.ui.ConfirmDialog
import com.blunderprint.app.ui.DownloadScreen
import com.blunderprint.app.ui.DrillScreen
import com.blunderprint.app.ui.EndgamesScreen
import com.blunderprint.app.ui.ExerciseScreen
import com.blunderprint.app.ui.FixScreen
import com.blunderprint.app.ui.GameScreen
import com.blunderprint.app.ui.GamesScreen
import com.blunderprint.app.ui.JoinScreen
import com.blunderprint.app.ui.JoinVariant
import com.blunderprint.app.ui.PhotoSheet
import com.blunderprint.app.ui.OwnScreen
import com.blunderprint.app.ui.PlanScreen
import com.blunderprint.app.ui.PlayScreen
import com.blunderprint.app.ui.ProgressColor
import com.blunderprint.app.ui.ProgressScreen
import com.blunderprint.app.ui.PuzzlesScreen
import com.blunderprint.app.ui.RecordScreen
import com.blunderprint.app.ui.ScanScreen
import com.blunderprint.app.ui.SetupScreen
import com.blunderprint.app.ui.SessionDoneScreen
import com.blunderprint.app.ui.SyncScreen
import com.blunderprint.app.ui.TodayScreen
import com.blunderprint.app.ui.TrainScreen
import com.blunderprint.app.ui.TypeScreen
import com.blunderprint.app.ui.openChessCom
import com.blunderprint.app.ui.openWebsite
import com.blunderprint.app.ui.sharePgn
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.codescanner.GmsBarcodeScannerOptions
import com.google.mlkit.vision.codescanner.GmsBarcodeScanning
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

/** The screens of the phone app. */
private enum class Screen {
    JOIN, TYPE, DOWNLOADING, TODAY, SYNC, TRAIN, DRILL, PUZZLES, ENDGAMES, DONE, GAMES, GAME, PROGRESS, REVIEW, PLAN, PLAY,
    BOOKS, BOOK, SCAN, FIX, EXERCISE, SETUP, RECORD, OWN,
}

/** What the Pegasus follows on the open board screen: its position, the move that led there, and whether the user may move. */
private data class BoardShown(val fen: String, val last: String, val interactive: Boolean)

/** The message shown when the code scanner can't start. */
private const val SCANNER_FAILED = "The code scanner didn't start. Type the address and code instead."

/** The only activity. It holds the screen state and calls the Python core through [Core]. */
class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent { BlunderprintTheme { App() } }
    }

    /** A tap on the Play notification while the app is open: the Play screen is asked for. */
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

    /** The whole app: picks the screen and runs the actions behind it. */
    @Composable
    private fun App() {
        val scope = rememberCoroutineScope()
        val lifecycle = LocalLifecycleOwner.current.lifecycle
        val window = this@MainActivity.window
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

        // Train: the Drill, the Puzzles and the Endgames. Only one session of each runs at a time.
        var trainMenu by remember { mutableStateOf<TrainMenu?>(null) }
        var trainNotice by remember { mutableStateOf<String?>(null) }
        var drill by remember { mutableStateOf<DrillView?>(null) }
        var drillChecking by remember { mutableStateOf(false) }
        var drillTrain by remember { mutableStateOf(false) }  // the drill is Train 10 min's
        var drillSummary by remember { mutableStateOf("") }   // Train 10 min: the drill's "8 cards, 6 solved"
        var drillLogged by remember { mutableStateOf("") }
        var categories by remember { mutableStateOf<Categories?>(null) }
        var puzzleSetup by remember { mutableStateOf<PuzzlesSetup?>(null) }
        var puzzleLoading by remember { mutableStateOf(false) }
        var puzzle by remember { mutableStateOf<PuzzleView?>(null) }
        var puzzleTrain by remember { mutableStateOf(false) }  // the puzzles are Train 10 min's
        var endgameMenu by remember { mutableStateOf<EndgamesMenu?>(null) }
        var endgameMessage by remember { mutableStateOf<String?>(null) }
        var endgame by remember { mutableStateOf<EndgameView?>(null) }
        var sessionDone by remember { mutableStateOf<SessionDone?>(null) }
        var own by remember { mutableStateOf<OwnView?>(null) }  // the open exercise on your own games
        var ownBack by remember { mutableStateOf(Screen.TRAIN) }  // where it goes back to
        var playBack by remember { mutableStateOf(Screen.TRAIN) }  // where Play goes back to
        var moreLabel by remember { mutableStateOf("") }      // "5 more" on the Session done screen, "" if none

        // Games: the list keeps its filter, search and scroll when a game is opened and left again.
        var gamesList by remember { mutableStateOf<GamesList?>(null) }
        var gamesShow by remember { mutableStateOf("count") }
        var gamesQuery by remember { mutableStateOf("") }
        val gamesScroll = rememberLazyListState()
        var gamesSyncing by remember { mutableStateOf(false) }
        var gamesToast by remember { mutableStateOf<String?>(null) }
        var gameSheet by remember { mutableStateOf<GameActions?>(null) }  // the actions sheet of a long-pressed game
        var game by remember { mutableStateOf<GameView?>(null) }
        var gameProgress by remember { mutableStateOf<String?>(null) }    // the analysis's words while it runs
        var gameError by remember { mutableStateOf<String?>(null) }       // why Analyse now failed
        var fromPlan by remember { mutableStateOf(false) }                // the drill or puzzles came from the Plan
        var gameBack by remember { mutableStateOf(Screen.GAMES) }         // where Back from a game goes
        var gameCategories by remember { mutableStateOf<GameCategories?>(null) }
        var gameSaved by remember { mutableStateOf("") }                  // the core's "Saved" after a note
        var plan by remember { mutableStateOf<PlanView?>(null) }
        var analysis by remember { mutableStateOf<AnalysisSettings?>(null) }

        // Progress: its view, the time control and range it shows (kept when it's left), and the coach's review to read.
        var progress by remember { mutableStateOf<ProgressView?>(null) }
        var progressTc by remember { mutableStateOf("all") }
        var progressLast by remember { mutableIntStateOf(20) }
        var review by remember { mutableStateOf<CoachReview?>(null) }

        // Books: the books, an open book, the read page (null while its photo reads), its last save, a diagram to
        // check, and an exercise. [photoPage] is the page number that a scan after an exercise's done card sets.
        var books by remember { mutableStateOf<BooksView?>(null) }
        var book by remember { mutableStateOf<BookView?>(null) }
        var scanView by remember { mutableStateOf<ScanView?>(null) }
        var saveResult by remember { mutableStateOf<SaveResult?>(null) }
        var fix by remember { mutableStateOf<FixView?>(null) }
        var exercise by remember { mutableStateOf<ExerciseView?>(null) }
        var photoSheet by remember { mutableStateOf(false) }
        var photoPage by remember { mutableStateOf<Int?>(null) }
        // The Pegasus (the board line and its card), the Lichess sign-in, the Chess.com hand-off and Play.
        var eboardStatus by remember { mutableStateOf<EboardStatus?>(null) }
        var eboardSettings by remember { mutableStateOf<EboardSettings?>(null) }
        var handoff by remember { mutableStateOf<EboardHandoff?>(null) }
        var lichess by remember { mutableStateOf<LichessSettings?>(null) }
        var lichessError by remember { mutableStateOf<String?>(null) }
        var playSetup by remember { mutableStateOf<PlaySetup?>(null) }
        var playState by remember { mutableStateOf<PlayView?>(null) }
        var playError by remember { mutableStateOf<String?>(null) }
        // The Pegasus's setup of an exercise, and a game recorded over the board: its start, the game, its end and its save.
        var setup by remember { mutableStateOf<SetupView?>(null) }
        var recordStart by remember { mutableStateOf<RecordStartView?>(null) }
        var record by remember { mutableStateOf<RecordView?>(null) }
        var recordEnd by remember { mutableStateOf<RecordEndView?>(null) }
        var recordSaved by remember { mutableStateOf<RecordSavedView?>(null) }
        val boardLine = eboardStatus?.takeIf { it.known }?.line  // shown under a board screen once a board was connected
        val boardTick by Pegasus.changes.collectAsState()
        val playRequest by playRequests.collectAsState()
        val seenPlayRequest = remember { playRequests.value }
        val todayRequest by todayRequests.collectAsState()
        val seenTodayRequest = remember { todayRequests.value }
        val openPlay = remember { this@MainActivity.intent?.getStringExtra(EXTRA_OPEN) == OPEN_PLAY }

        // One sync round. If the backend dropped this phone, show the removed join screen and return false.
        suspend fun syncRound(): Boolean {
            val round = Core.syncRound()
            if (round.newGames > 0) AnalysisWorker.scheduleIfEnabled(this@MainActivity)
            if (round.state != "removed") return true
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
                Screen.GAMES -> gamesList = Core.gamesScreen(gamesShow, gamesQuery)
                Screen.PLAN -> plan = Core.planScreen()
                Screen.PROGRESS -> progress = Core.progressScreen(progressTc, progressLast)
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
                TodayWidget.refresh(this@MainActivity)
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

        // An answer, attempt or finished session is written to the phone's log: a sync round soon.
        // The home-screen card shows the drill's count and the tasks, so it is asked to update too.
        fun answered() {
            SyncWorker.soon(this@MainActivity)
            TodayWidget.refresh(this@MainActivity)
        }

        // The Session done screen. Train 10 min joins the drill's summary and the puzzles' with " · ".
        fun showDone(finished: SessionDone, more: String) {
            val parts = if (puzzleTrain) listOf(drillSummary, finished.summary) else listOf(finished.summary)
            sessionDone = finished.copy(
                summary = parts.filter { it.isNotEmpty() }.joinToString(" · "),
                logged = finished.logged.ifEmpty { drillLogged },
            )
            moreLabel = if (puzzleTrain) "" else more
            screen = Screen.DONE
        }

        // A puzzle answer: a finished session goes to the Session done screen, anything else is shown.
        fun applyPuzzle(view: PuzzleView) {
            if (view.state == "done") {
                puzzle = null
                showDone(SessionDone(view.heading, view.summary, view.logged, view.praise, view.noneSolved), view.moreLabel)
            } else {
                puzzle = view
            }
        }

        // Back to Today from the Session done screen: the Train 10 min session is over.
        fun backToToday() {
            sessionDone = null
            drillSummary = ""
            drillLogged = ""
            puzzleTrain = false
            moreLabel = ""
            screen = Screen.TODAY
        }

        // Starts a puzzle session; [train] is Train 10 min's five on this week's focus.
        suspend fun loadPuzzles(theme: String, difficulty: String, train: Boolean) {
            puzzleLoading = true
            try {
                puzzleTrain = train
                if (!train) {
                    drillSummary = ""
                    drillLogged = ""
                }
                applyPuzzle(Core.puzzlesStart(theme, difficulty, train))
            } finally {
                puzzleLoading = false
            }
        }

        // Opens the free Drill: its first card, or the empty state. [category] "" is every due card (Plan's focus
        // passes its mistake kind).
        suspend fun openDrill(category: String = "") {
            trainNotice = null
            drillTrain = false
            fromPlan = false
            drill = Core.drillStart(false, category)
            screen = Screen.DRILL
        }

        // Train 10 min: the drill's due cards first; with none, straight to the puzzles.
        suspend fun startTraining() {
            trainNotice = null
            drillTrain = true
            drillSummary = ""
            drillLogged = ""
            val view = Core.drillStart(true)
            if (view.next == "puzzles") {
                screen = Screen.PUZZLES
                loadPuzzles("", "", true)
            } else {
                drill = view
                screen = Screen.DRILL
            }
        }

        // Leaves the drill (×, or back). Train 10 min ends with its words on the Session done screen; the free
        // Drill goes back to Train with what it logged.
        suspend fun leaveDrill() {
            val left = Core.drillLeave()
            answered()
            drill = null
            if (drillTrain) {
                drillTrain = false
                sessionDone = left.copy(heading = "Session ended")
                moreLabel = ""
                screen = Screen.DONE
            } else if (fromPlan) {
                fromPlan = false
                plan = Core.planScreen()
                screen = Screen.PLAN
            } else {
                trainNotice = left.logged
                screen = Screen.TRAIN
            }
        }

        // The card after Next card or Skip. After the last card of Train 10 min the drill's summary is kept and the
        // puzzles start.
        suspend fun nextCard(view: DrillView) {
            answered()
            if (view.next == "puzzles") {
                drillSummary = view.summary
                drillLogged = view.logged
                drill = null
                screen = Screen.PUZZLES
                loadPuzzles("", "", true)
            } else {
                drill = view
            }
        }

        // One move of the drill. "Checking your move…" shows while Stockfish judges it.
        suspend fun moveDrill(uci: String) {
            drillChecking = true
            try {
                drill = Core.drillMove(uci)
            } finally {
                drillChecking = false
            }
            answered()
        }

        // × on the puzzles: the session ends with its words.
        suspend fun endPuzzles() {
            val more = puzzle?.moreLabel.orEmpty()
            val finished = Core.puzzlesEnd()
            answered()
            puzzle = null
            showDone(finished, more)
        }

        // "5 more": the same kind of session again, from the Session done screen.
        suspend fun morePuzzles() {
            sessionDone = null
            puzzleTrain = false
            screen = Screen.PUZZLES
            applyPuzzle(Core.puzzlesMore())
        }

        // Opens the Puzzles setup from Train.
        fun openPuzzleSetup() {
            trainNotice = null
            puzzle = null
            puzzleTrain = false
            screen = Screen.PUZZLES
        }

        // Opens the Endgames list from Train.
        fun openEndgames() {
            trainNotice = null
            endgame = null
            endgameMessage = null
            screen = Screen.ENDGAMES
        }

        // Done for today on the Endgames: the log's words show on the list.
        suspend fun finishEndgamesDay() {
            endgameMessage = Core.endgamesDone()
            endgame = null
            endgameMenu = Core.endgamesScreen()
            answered()
        }

        // Leaves a position being played, back to the list of topics.
        suspend fun leaveEndgame() {
            endgame = null
            endgameMenu = Core.endgamesScreen()
        }

        // Reloads the Games list with its filter and search.
        suspend fun reloadGames() {
            gamesList = Core.gamesScreen(gamesShow, gamesQuery)
        }

        // Opens a game on your best move, or your first mistake, or the start; its note and progress start empty. [at] is
        // the move to open on instead (Today's best move, a row of Progress), and [back] where the back arrow goes.
        suspend fun openGame(id: Int, at: Int = -1, back: Screen = Screen.GAMES) {
            gameBack = back
            gameSaved = ""
            gameProgress = null
            gameError = null
            game = Core.gameOpen(id, at)
            screen = Screen.GAME
        }

        // Opens an exercise on your own games ("playout", "hanging", "spot"; [gameId] for one game's "spot").
        suspend fun openOwn(kind: String, back: Screen, gameId: Int = 0) {
            trainNotice = null
            own = null
            ownBack = back
            screen = Screen.OWN
            own = Core.ownOpen(kind, gameId)
        }

        // Shows an answer of the exercise. A closed one leaves: for its game, or back to where it was opened.
        suspend fun showOwn(view: OwnView) {
            if (screen != Screen.OWN) return
            if (!view.closed) {
                own = view
                return
            }
            own = null
            trainNotice = view.message.takeIf { it.isNotEmpty() && ownBack != Screen.TODAY }  // Today's own cards say it
            answered()
            val opened = view.game
            when {
                opened != null -> openGame(opened.id, opened.ply, if (ownBack == Screen.GAME) gameBack else ownBack)
                else -> screen = ownBack
            }
        }

        // Sync games: the button says "Syncing…" meanwhile, then the core's toast, and the list is reloaded.
        suspend fun syncGames() {
            gamesSyncing = true
            try {
                val result = Core.gamesSync()
                gamesToast = result.toast.takeIf { it.isNotEmpty() }
                reloadGames()
            } finally {
                gamesSyncing = false
            }
        }

        // An action of a game's actions sheet. "open" opens the game; the others show their toast, a website goes
        // to the browser and a PGN to the share sheet. The list is reloaded after it.
        suspend fun gameAction(id: Int, action: String) {
            if (action == "open") {
                openGame(id)
                return
            }
            val result = Core.gameAction(id, action)
            gamesToast = result.toast.takeIf { it.isNotEmpty() }
            if (result.url.isNotEmpty()) openWebsite(this@MainActivity, result.url)
            if (result.pgn.isNotEmpty()) sharePgn(this@MainActivity, "Blunderprint game", result.pgn)
            reloadGames()
        }

        // Analyses the open game on the phone now. Its progress words show under the detail until it's done.
        // When the engine fails, its words stay there instead (until the game is opened again).
        suspend fun analyseGame() {
            gameProgress = "Analysing…"
            gameError = null
            try {
                val (view, error) = Core.gameAnalyse { text -> gameProgress = text }
                game = view
                gameError = error.ifEmpty { null }
            } finally {
                gameProgress = null
            }
        }

        // The overflow menu of the open game: Share PGN, Open on website, Analyse again, Flip board.
        suspend fun gameMenu(id: String) {
            val current = game ?: return
            when (id) {
                "share" -> {
                    val pgn = Core.gamePgn()
                    sharePgn(this@MainActivity, pgn.name, pgn.pgn)
                }
                "website" -> {
                    val result = Core.gameAction(current.id, "website")
                    if (result.url.isNotEmpty()) openWebsite(this@MainActivity, result.url)
                }
                "analyse" -> analyseGame()
                "flip" -> game = Core.gameFlip()
                "spot" -> openOwn("spot", Screen.GAME, current.id)
            }
        }

        // A focus button of the Plan: "drill" starts the Drill on that mistake kind, "puzzles" the puzzles on the theme.
        // Back from either returns to the Plan.
        suspend fun planFocus(action: PlanAction) {
            when (action.kind) {
                "drill" -> {
                    openDrill(action.arg)
                    fromPlan = true
                }
                "puzzles" -> {
                    fromPlan = true
                    screen = Screen.PUZZLES
                    loadPuzzles(action.arg, "", false)
                }
            }
        }

        // Ticking a task of the Plan saves it, and asks for a sync soon.
        suspend fun tickPlan(id: Int, date: String, done: Boolean) {
            plan = Core.planTick(id, date, done)
            answered()
        }

        // The Analysis switch: the setting is saved, and the background analysis is scheduled or cancelled with it.
        suspend fun setAnalysis(on: Boolean) {
            analysis = Core.analysisEnable(on)
            if (on) AnalysisWorker.schedule(this@MainActivity) else AnalysisWorker.cancel(this@MainActivity)
        }

        // Reloads the Progress with its time control and range.
        suspend fun reloadProgress() {
            progress = Core.progressScreen(progressTc, progressLast)
        }

        // Opens the coach's review: the latest one ("" ) or the one with [uid]. It shows a spinner until it's read.
        suspend fun openReview(uid: String) {
            review = null
            screen = Screen.REVIEW
            review = Core.coachReview(uid)
        }

        // The board line under a board screen: the board's settings when it's connected, else connecting to it.
        fun boardLineTap() {
            if (eboardStatus?.connected == true) screen = Screen.SYNC else Pegasus.connect(this@MainActivity)
        }

        // Shows the game being recorded: its lights (the move to copy) go to the Pegasus.
        fun showRecord(view: RecordView) {
            record = view
            Pegasus.lights(view.leds)
        }

        // A move the Pegasus's board made is played on the open board screen, as a tap is.
        fun boardMove(uci: String) {
            when (screen) {
                Screen.DRILL -> scope.launch { moveDrill(uci) }
                Screen.PUZZLES -> scope.launch {
                    applyPuzzle(Core.puzzlesMove(uci))
                    answered()
                }
                Screen.ENDGAMES -> scope.launch {
                    endgame = Core.endgamesMove(uci)
                    answered()
                }
                Screen.PLAY -> scope.launch { playState = Core.playMove(uci) }
                Screen.OWN -> if (own?.follow == true) scope.launch { showOwn(Core.ownMove(uci)) }
                Screen.EXERCISE -> scope.launch {
                    exercise = Core.exerciseMove(uci)
                    answered()
                }
                Screen.RECORD -> if (record != null) scope.launch { showRecord(Core.recordMove(uci)) }
                else -> Unit
            }
        }

        // Shows a setup view: its lights go to the Pegasus.
        fun showSetup(view: SetupView) {
            setup = view
            Pegasus.lights(view.leds)
        }

        // Turns the Pegasus's lights off, as a screen without a board does (the core's position of none).
        suspend fun lightsOff() {
            Pegasus.lights(Core.eboardPosition("", "", false).leds)
        }

        // Opens the setup of the open exercise on the board: the first step's lights go to the Pegasus.
        suspend fun openSetup() {
            showSetup(Core.setupStart(exercise?.uid.orEmpty()))
            screen = Screen.SETUP
        }

        // Leaves the setup for the exercise: the setup stops and the lights go off.
        suspend fun leaveSetup() {
            Core.setupStop()
            lightsOff()
            setup = null
            screen = Screen.EXERCISE
        }

        // A button of the setup, by its id: "all" lights every target square, "screen" solves on the screen, and
        // "connect" connects the board (the no-board card).
        suspend fun setupButton(id: String) {
            when (id) {
                "all" -> showSetup(Core.setupAll())
                "connect" -> Pegasus.connect(this@MainActivity)
                "screen" -> leaveSetup()
                else -> Unit
            }
        }

        // Shows the start screen of a recording: its lights (the start position) go to the Pegasus.
        fun showRecordStart(view: RecordStartView) {
            recordStart = view
            Pegasus.lights(view.leds)
        }

        // Record a game, from Train › Play: the start screen, with the start position's lights.
        suspend fun openRecord() {
            record = null
            recordEnd = null
            recordSaved = null
            showRecordStart(Core.recordScreen())
            screen = Screen.RECORD
        }

        // Leaves a recording for Train's Play: the lights go off.
        suspend fun leaveRecord() {
            if (recordSaved == null) Core.recordStop()
            lightsOff()
            record = null
            recordEnd = null
            recordSaved = null
            screen = Screen.PLAY
        }

        // Saves the recording as a game with the result the dialog chose. The game is in Games, and it's analysed then.
        suspend fun saveRecord(result: String) {
            recordEnd = null
            val saved = Core.recordSave(result)
            recordSaved = saved
            lightsOff()
            if (saved.gameId != null) AnalysisWorker.schedule(this@MainActivity)
            answered()
        }

        // The Lichess sign-in: Lichess's own page opens in the browser, and the card polls until it's done.
        suspend fun connectLichess() {
            lichessError = null
            val url = Core.lichessConnect()
            if (url.isNotEmpty()) openWebsite(this@MainActivity, url)
            lichess = Core.lichessSettings()
        }

        // One poll of the sign-in. When it's done, the Play setup is read again: it may now offer games.
        suspend fun pollLichess(): Boolean {
            val poll = Core.lichessPoll()
            lichess = poll.settings
            lichessError = poll.error.ifEmpty { null }
            if (poll.done && screen == Screen.PLAY) playSetup = Core.playScreen()
            return poll.done
        }

        // A button of the Lichess card: connect (or connect again), stop waiting, or disconnect.
        suspend fun lichessButton(id: String) {
            lichessError = null
            when (id) {
                "connect", "again" -> connectLichess()
                "stop" -> lichess = Core.lichessStop()
                "disconnect" -> lichess = Core.lichessDisconnect()
            }
        }

        // A button of the Electronic board card: connect, disconnect, or forget the board.
        fun boardButton(id: String) {
            when (id) {
                "connect" -> Pegasus.connect(this@MainActivity)
                "disconnect" -> Pegasus.disconnect()
                "forget" -> {
                    Pegasus.disconnect()
                    scope.launch { eboardSettings = Core.eboardForget() }
                }
            }
        }

        // Starts a game from the Play setup. A game that has begun runs in the PlayService, with the screen off.
        suspend fun startPlay(opponent: String, clock: String, rated: Boolean, friend: String, level: Int, colour: String) {
            playError = null
            val view = Core.playStart(opponent, clock, rated, friend, level, colour)
            playState = view
            playError = view.error
            if (view.state == "waiting" || view.state == "playing") PlayService.start(this@MainActivity)
        }

        // Continues the game still going on, from the Play setup.
        suspend fun continuePlay() {
            val view = Core.playResume()
            playState = view
            if (view.state == "waiting" || view.state == "playing") PlayService.start(this@MainActivity)
        }

        // New game, after a finished one: the setup comes back.
        suspend fun newPlayGame() {
            playError = null
            playState = Core.playNew()
            playSetup = Core.playScreen()
        }

        // Play on Chess.com: the board is let go and the Chess.com app opens. Train shows the banner until the board is taken back.
        suspend fun playChessCom() {
            handoff = Pegasus.release(this@MainActivity)
            openChessCom(this@MainActivity)
        }

        // Take the board back: it connects again, and the banner goes.
        suspend fun takeBoardBack() {
            Pegasus.takeBack(this@MainActivity)
            handoff = null
        }

        // Back from the puzzles' setup: to the Plan when its focus button opened them, else to Train.
        fun puzzlesBack() {
            screen = if (fromPlan) Screen.PLAN else Screen.TRAIN
            fromPlan = false
        }

        // Android back: the same as the top bar's button of the screen.
        fun trainBack() {
            when (screen) {
                Screen.TRAIN -> screen = Screen.TODAY
                Screen.PLAY -> screen = playBack
                Screen.DRILL -> scope.launch { leaveDrill() }
                Screen.PUZZLES -> if (puzzle == null) puzzlesBack() else scope.launch { endPuzzles() }
                Screen.ENDGAMES -> if (endgame == null) screen = Screen.TRAIN else scope.launch { leaveEndgame() }
                Screen.DONE -> backToToday()
                else -> Unit
            }
        }

        // The page photo is kept in cacheDir/scans until the page is saved, or the scan is left.
        val scansDir = File(this@MainActivity.cacheDir, "scans")
        val photoFile = File(scansDir, "page.jpg")

        // Deletes the page photos.
        fun deletePhotos() {
            scansDir.listFiles()?.forEach { it.delete() }
        }

        // Drops the read page and its photo.
        fun endScan() {
            scanView = null
            saveResult = null
            fix = null
            deletePhotos()
        }

        // Reads the photo on the analysis thread, then shows the page. After an exercise's "Scan page n" its number is set.
        suspend fun readPage() {
            exercise = null
            fix = null
            saveResult = null
            scanView = null
            screen = Screen.SCAN
            Core.scanRead(photoFile.absolutePath)
            val page = photoPage
            photoPage = null
            scanView = if (page == null) Core.scanView() else Core.scanSet("page", page)
        }

        // The photo from the camera app (it writes into the scans folder) or the gallery (copied there).
        val takePhoto = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { taken ->
            if (taken) scope.launch { readPage() }
        }
        val choosePhoto = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
            if (uri != null) {
                scope.launch {
                    val copied = withContext(Dispatchers.IO) {
                        runCatching {
                            scansDir.mkdirs()
                            val input = this@MainActivity.contentResolver.openInputStream(uri)
                            input?.use { stream -> photoFile.outputStream().use { output -> stream.copyTo(output) } }
                        }.isSuccess && photoFile.isFile
                    }
                    if (copied) readPage()
                }
            }
        }

        // Opens a book's pages.
        suspend fun openBook(uid: String) {
            book = Core.bookOpen(uid)
            screen = Screen.BOOK
        }

        // Opens the diagram n of the read page, to check it.
        suspend fun openFix(n: Int) {
            fix = Core.scanDiagram(n)
            screen = Screen.FIX
        }

        // The primary button "check" (and "Check by hand"): the first diagram to look at, or the first one.
        suspend fun checkDiagrams() {
            val view = scanView ?: return
            val n = view.diagrams.firstOrNull { it.status == "check" || it.status == "impossible" }?.n
                ?: view.diagrams.firstOrNull()?.n
                ?: return
            openFix(n)
        }

        // Saves the read page: at once when it's new, or with [replace] over the page already in its book. A save the core
        // refuses (its problem: no book, no page number, a diagram to check) shows those words on the page.
        suspend fun savePage(replace: Boolean) {
            val result = Core.scanSave(replace)
            saveResult = result
            if (result.saved) {
                deletePhotos()
                answered()
            } else if (result.problem.isNotEmpty()) {
                scanView = Core.scanView()
            }
        }

        // Leaves the scan: the read page is dropped, and the Books show.
        suspend fun leaveScan() {
            Core.scanCancel()
            endScan()
            screen = Screen.BOOKS
        }

        // Back from a diagram's check to the read page, as it is now.
        suspend fun backFromFix() {
            fix = null
            scanView = Core.scanView()
            screen = Screen.SCAN
        }

        // The check's next step: the next square or diagram, or back to the page when the page is checked.
        suspend fun nextFix() {
            val next = Core.scanNext()
            if (next.next?.id == "done") {
                backFromFix()
            } else {
                fix = next
            }
        }

        // Opens the page's first open exercise.
        suspend fun openExercise(pageUid: String) {
            endScan()
            exercise = Core.exerciseStart(pageUid, 0)
            screen = Screen.EXERCISE
        }

        // Leaves an exercise: back to its book.
        suspend fun leaveExercise() {
            val bookUid = exercise?.bookUid.orEmpty()
            exercise = null
            if (bookUid.isEmpty()) {
                screen = Screen.BOOKS
            } else {
                openBook(bookUid)
            }
        }

        // Android back on the Books screens: Books to Train, a book to Books, and the scan, the check and an exercise
        // to the screen they came from.
        suspend fun booksBack() {
            when (screen) {
                Screen.BOOKS -> screen = Screen.TRAIN
                Screen.BOOK -> screen = Screen.BOOKS
                Screen.SCAN -> leaveScan()
                Screen.FIX -> backFromFix()
                Screen.EXERCISE -> leaveExercise()
                else -> Unit
            }
        }

        LaunchedEffect(Unit) {
            // The board connects again when the app starts, unless it went to Chess.com (then its banner comes back).
            if (Pegasus.handedOff(this@MainActivity)) handoff = Core.eboardHandoff(true)
            Pegasus.autoConnect(this@MainActivity)
            val state = Core.state()
            if (state.connected) {
                screen = if (openPlay) Screen.PLAY else Screen.TODAY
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
                Screen.TRAIN -> trainMenu = Core.trainScreen()
                Screen.PUZZLES -> puzzleSetup = Core.puzzlesScreen()
                Screen.ENDGAMES -> endgameMenu = Core.endgamesScreen()
                Screen.SYNC -> {
                    syncState = Core.syncScreen(false)  // at once, from what's here
                    syncState = Core.syncScreen(true)   // then with the backend's devices and numbers
                    analysis = Core.analysisSettings()
                    eboardSettings = Core.eboardSettings()
                    lichess = Core.lichessSettings()
                }
                Screen.PLAY -> playSetup = Core.playScreen()
                Screen.GAMES -> reloadGames()
                Screen.PLAN -> plan = Core.planScreen()
                Screen.PROGRESS -> reloadProgress()
                Screen.BOOKS -> books = Core.booksScreen()
                else -> Unit
            }
        }

        // The Pegasus's line and, on the Settings screen, its card reload when the board changes.
        LaunchedEffect(boardTick) {
            eboardStatus = Core.eboardStatus()
            if (screen == Screen.SYNC) eboardSettings = Core.eboardSettings()
            // The setup goes on with what stands on the board; the start screen of a recording shows when it matches.
            if (screen == Screen.SETUP) showSetup(Core.setupOccupancy())
            if (screen == Screen.RECORD && record == null) showRecordStart(Core.recordScreen())
        }

        // The position stands: the exercise opens after a moment, and its board then follows the Pegasus.
        LaunchedEffect(setup?.done) {
            if (setup?.done == null) return@LaunchedEffect
            delay(1500)
            if (screen == Screen.SETUP) {
                setup = null
                screen = Screen.EXERCISE
            }
        }

        // The position of the open board screen goes to the Pegasus: its lights show the move to copy.
        val shown: BoardShown? = when (screen) {
            Screen.DRILL -> drill?.board?.let { BoardShown(it.fen, drill?.turn?.last.orEmpty(), it.legal.isNotEmpty()) }
            Screen.PUZZLES -> puzzle?.board?.let {
                BoardShown(it.fen, puzzle?.turn?.last.orEmpty(), it.legal.isNotEmpty())
            }
            Screen.ENDGAMES -> endgame?.board?.let { BoardShown(it.fen, "", it.legal.isNotEmpty()) }
            Screen.PLAY -> playState?.board?.let { BoardShown(it.fen, "", it.legal.isNotEmpty()) }
            Screen.EXERCISE -> exercise?.board?.let { BoardShown(it.fen, "", it.legal.isNotEmpty()) }
            Screen.OWN -> own?.takeIf { it.follow }?.board?.let { BoardShown(it.fen, "", it.legal.isNotEmpty()) }
            else -> null
        }
        LaunchedEffect(shown) {
            val position = shown
            val answer = Core.eboardPosition(
                position?.fen.orEmpty(),
                position?.last.orEmpty(),
                position?.interactive ?: false,
            )
            Pegasus.lights(answer.leds)
            eboardStatus = Core.eboardStatus()
        }

        // A move the Pegasus's board makes is played on the open board screen (see boardMove).
        DisposableEffect(Unit) {
            Pegasus.onMove = { uci -> boardMove(uci) }
            onDispose { Pegasus.onMove = null }
        }

        // The Lichess sign-in is polled every second while the card waits for the browser's approval.
        LaunchedEffect(lichess?.waiting == true) {
            if (lichess?.waiting != true) return@LaunchedEffect
            while (!pollLichess()) delay(1000)
        }

        // On the Play screen the game's view is read every 300 ms.
        LaunchedEffect(screen) {
            if (screen != Screen.PLAY) return@LaunchedEffect
            while (true) {
                playState = Core.playView()
                delay(300)
            }
        }

        // A tap on the Play notification while the app is open opens the Play screen.
        LaunchedEffect(playRequest) {
            if (playRequest != seenPlayRequest && screen != null) screen = Screen.PLAY
        }

        // A tap on the home-screen card while the app is open opens Today.
        LaunchedEffect(todayRequest) {
            if (todayRequest != seenTodayRequest && screen != null) screen = Screen.TODAY
        }

        // A drill, puzzle or endgame answer that says "then": the core's next move comes after its delay.
        LaunchedEffect(drill) {
            val view = drill ?: return@LaunchedEffect
            if (view.thenContinue) {
                delay(view.delayMs)
                drill = Core.drillContinue()
            }
        }
        LaunchedEffect(puzzle) {
            val view = puzzle ?: return@LaunchedEffect
            if (view.thenContinue) {
                delay(view.delayMs)
                applyPuzzle(Core.puzzlesContinue())
            }
        }
        LaunchedEffect(endgame) {
            val view = endgame ?: return@LaunchedEffect
            if (view.thenContinue) {
                delay(view.delayMs)
                endgame = Core.endgamesContinue()
            }
        }

        LaunchedEffect(own) {
            val view = own ?: return@LaunchedEffect
            if (view.thenContinue) {
                delay(view.delayMs)
                showOwn(Core.ownContinue())
            }
        }

        // The screen stays on while a card, puzzle, endgame or exercise is shown.
        val keepOn = screen == Screen.OWN || screen == Screen.DRILL || screen == Screen.PUZZLES || screen == Screen.ENDGAMES ||
            gameProgress != null || (screen == Screen.PLAY && playState?.state == "playing")
        DisposableEffect(keepOn) {
            if (keepOn) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            onDispose { window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) }
        }

        DisposableEffect(lifecycle) {
            val observer = LifecycleEventObserver { _, event ->
                if (event == Lifecycle.Event.ON_RESUME) {
                    scope.launch { resume() }
                    scope.launch { if (lichess?.waiting == true) pollLichess() }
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
                    onStartTraining = { scope.launch { startTraining() } },
                    onBestMove = { best -> scope.launch { openGame(best.gameId, best.at, Screen.TODAY) } },
                    onPick = { pick -> scope.launch { openOwn(pick.kind, Screen.TODAY, pick.gameId) } },
                    onAction = { action ->
                        when (action.kind) {
                            "play" -> {
                                playBack = Screen.TODAY
                                screen = Screen.PLAY
                            }
                            "game" -> scope.launch { openGame(action.gameId, -1, Screen.TODAY) }
                            else -> scope.launch { openOwn(action.kind, Screen.TODAY, action.gameId) }
                        }
                    },
                    onTrain = { screen = Screen.TRAIN },
                    onGames = { screen = Screen.GAMES },
                    onProgress = { screen = Screen.PROGRESS },
                    onPlan = { screen = Screen.PLAN },
                )
                Screen.SYNC -> SyncScreen(
                    screen = syncState,
                    analysis = analysis,
                    onBack = { screen = Screen.TODAY },
                    onSyncNow = { syncNow() },
                    onRemove = { removing = it },
                    onStop = { confirmStop = true },
                    onAnalysis = { on -> scope.launch { setAnalysis(on) } },
                    eboard = eboardSettings,
                    lichess = lichess,
                    lichessError = lichessError,
                    onBoard = { id -> boardButton(id) },
                    onLichess = { id -> scope.launch { lichessButton(id) } },
                )
                Screen.TRAIN -> TrainScreen(
                    menu = trainMenu,
                    notice = trainNotice,
                    onDrill = { scope.launch { openDrill() } },
                    onPuzzles = { openPuzzleSetup() },
                    onEndgames = { openEndgames() },
                    onBooks = { screen = Screen.BOOKS },
                    handoff = handoff,
                    onPlay = {
                        playBack = Screen.TRAIN
                        screen = Screen.PLAY
                    },
                    onTakeBack = { scope.launch { takeBoardBack() } },
                    onOwn = { kind -> scope.launch { openOwn(kind, Screen.TRAIN) } },
                    onToday = { screen = Screen.TODAY },
                    onGames = { screen = Screen.GAMES },
                    onProgress = { screen = Screen.PROGRESS },
                    onPlan = { screen = Screen.PLAN },
                )
                Screen.DRILL -> DrillScreen(
                    view = drill,
                    checking = drillChecking,
                    categories = categories,
                    onMove = { uci -> scope.launch { moveDrill(uci) } },
                    onStep = { delta -> scope.launch { drill = Core.drillStep(delta) } },
                    onShow = { which -> scope.launch { drill = Core.drillShow(which) } },
                    onSkip = { scope.launch { nextCard(Core.drillSkip()) } },
                    onNext = { scope.launch { nextCard(Core.drillNext()) } },
                    onLeave = { scope.launch { leaveDrill() } },
                    onWrong = { id -> scope.launch { drill = Core.drillWrong(id); answered() } },
                    onOpenCategories = { scope.launch { categories = Core.drillCategories() } },
                    onCategory = { name -> scope.launch { drill = Core.drillSetCategory(name); answered() } },
                    onUndo = { scope.launch { drill = Core.drillUndo(); answered() } },
                    onShare = {
                        scope.launch {
                            val pgn = Core.drillPgn()
                            sharePgn(this@MainActivity, pgn.name, pgn.pgn)
                        }
                    },
                    onIncludeAll = { on -> scope.launch { drill = Core.drillIncludeAll(on) } },
                    boardLine = boardLine,
                    onBoardLine = { boardLineTap() },
                )
                Screen.PUZZLES -> PuzzlesScreen(
                    setup = puzzleSetup,
                    loading = puzzleLoading,
                    view = puzzle,
                    onBack = { puzzlesBack() },
                    onStart = { theme, difficulty -> scope.launch { loadPuzzles(theme, difficulty, false) } },
                    onEnd = { scope.launch { endPuzzles() } },
                    onMove = { uci -> scope.launch { applyPuzzle(Core.puzzlesMove(uci)); answered() } },
                    onStep = { delta -> scope.launch { puzzle = Core.puzzlesStep(delta) } },
                    onShow = { which -> scope.launch { puzzle = Core.puzzlesShow(which) } },
                    onSkip = { scope.launch { applyPuzzle(Core.puzzlesSkip()); answered() } },
                    onNext = { scope.launch { applyPuzzle(Core.puzzlesNext()); answered() } },
                    boardLine = boardLine,
                    onBoardLine = { boardLineTap() },
                    onShare = {
                        scope.launch {
                            val pgn = Core.puzzlesPgn()
                            sharePgn(this@MainActivity, pgn.name, pgn.pgn)
                        }
                    },
                )
                Screen.ENDGAMES -> EndgamesScreen(
                    menu = endgameMenu,
                    view = endgame,
                    message = endgameMessage,
                    onBack = { trainBack() },
                    onStart = { topic ->
                        scope.launch {
                            endgameMessage = null
                            endgame = Core.endgamesStart(topic)
                        }
                    },
                    onDone = { scope.launch { finishEndgamesDay() } },
                    onMove = { uci -> scope.launch { endgame = Core.endgamesMove(uci); answered() } },
                    onTakeback = { scope.launch { endgame = Core.endgamesTakeback() } },
                    onPlayOn = { scope.launch { endgame = Core.endgamesPlayon() } },
                    onHint = { scope.launch { endgame = Core.endgamesHint() } },
                    onGiveUp = { scope.launch { endgame = Core.endgamesGiveup(); answered() } },
                    onAgain = { scope.launch { endgame = Core.endgamesAgain(); answered() } },
                    onNext = { scope.launch { endgame = Core.endgamesNext(); answered() } },
                    boardLine = boardLine,
                    onBoardLine = { boardLineTap() },
                )
                Screen.GAMES -> GamesScreen(
                    list = gamesList,
                    query = gamesQuery,
                    syncing = gamesSyncing,
                    toast = gamesToast,
                    actions = gameSheet,
                    listState = gamesScroll,
                    onShow = { show ->
                        gamesShow = show
                        scope.launch { reloadGames() }
                    },
                    onQuery = { text ->
                        gamesQuery = text
                        scope.launch { reloadGames() }
                    },
                    onSync = { scope.launch { syncGames() } },
                    onOpen = { id -> scope.launch { openGame(id) } },
                    onActions = { id -> scope.launch { gameSheet = Core.gameActions(id) } },
                    onAction = { action ->
                        val sheet = gameSheet
                        gameSheet = null
                        if (sheet != null) scope.launch { gameAction(sheet.id, action) }
                    },
                    onDismissActions = { gameSheet = null },
                    onToastShown = { gamesToast = null },
                    onToday = { screen = Screen.TODAY },
                    onTrain = { screen = Screen.TRAIN },
                    onProgress = { screen = Screen.PROGRESS },
                    onPlan = { screen = Screen.PLAN },
                )
                Screen.GAME -> GameScreen(
                    view = game,
                    progress = gameProgress,
                    error = gameError,
                    categories = gameCategories,
                    saved = gameSaved,
                    onBack = {
                        game = null
                        gameCategories = null
                        screen = gameBack
                    },
                    onMenu = { id -> scope.launch { gameMenu(id) } },
                    onStep = { delta -> scope.launch { game = Core.gameStep(delta) } },
                    onGoto = { ply -> scope.launch { game = Core.gameGoto(ply) } },
                    onFocus = { ply -> scope.launch { game = Core.gameGoto(ply, focus = true) } },
                    onAnalyse = { scope.launch { analyseGame() } },
                    onHideEngine = { on -> scope.launch { game = Core.gameHideEngine(on) } },
                    onOpenCategories = { ply ->
                        scope.launch {
                            gameCategories = null
                            gameCategories = Core.gameCategories(ply)
                        }
                    },
                    onCategory = { ply, category ->
                        scope.launch {
                            gameCategories = null
                            game = Core.gameSetCategory(ply, category)
                        }
                    },
                    onNotes = { text -> scope.launch { gameSaved = Core.gameNotes(text) } },
                    backLabel = when (gameBack) {
                        Screen.PROGRESS -> "Back to Progress"
                        Screen.TODAY -> "Back to Today"
                        Screen.TRAIN -> "Back to Train"
                        else -> "Back to Games"
                    },
                )
                Screen.PLAN -> PlanScreen(
                    plan = plan,
                    onFocus = { action -> scope.launch { planFocus(action) } },
                    onTick = { id, date, done -> scope.launch { tickPlan(id, date, done) } },
                    onDaily = { on ->
                        scope.launch {
                            plan = Core.planDaily(on)
                            answered()
                        }
                    },
                    onMilestone = { id, done ->
                        scope.launch {
                            plan = Core.planMilestone(id, done)
                            answered()
                        }
                    },
                    onToday = { screen = Screen.TODAY },
                    onTrain = { screen = Screen.TRAIN },
                    onGames = { screen = Screen.GAMES },
                    onProgress = { screen = Screen.PROGRESS },
                )
                Screen.PROGRESS -> ProgressScreen(
                    view = progress,
                    onTimeControl = { tc ->
                        progressTc = tc
                        scope.launch { reloadProgress() }
                    },
                    onRange = { last ->
                        progressLast = last
                        scope.launch { reloadProgress() }
                    },
                    onCoach = { scope.launch { openReview("") } },
                    onMove = { id, ply -> scope.launch { openGame(id, ply, Screen.PROGRESS) } },
                    onPlayOut = { scope.launch { openOwn("playout", Screen.PROGRESS) } },
                    onToday = { screen = Screen.TODAY },
                    onTrain = { screen = Screen.TRAIN },
                    onGames = { screen = Screen.GAMES },
                    onPlan = { screen = Screen.PLAN },
                )
                Screen.REVIEW -> CoachReviewScreen(
                    review = review,
                    onBack = { screen = Screen.PROGRESS },
                    onOlder = { uid -> scope.launch { openReview(uid) } },
                )
                Screen.BOOKS -> BooksScreen(
                    view = books,
                    onBack = { screen = Screen.TRAIN },
                    onScan = {
                        photoPage = null
                        photoSheet = true
                    },
                    onRedo = { scope.launch { openDrill("book") } },
                    onOpen = { uid -> scope.launch { openBook(uid) } },
                )
                Screen.BOOK -> BookScreen(
                    view = book,
                    onBack = { screen = Screen.BOOKS },
                    onOpenPage = { uid -> scope.launch { openExercise(uid) } },
                    onRename = { name ->
                        scope.launch {
                            book = Core.bookRename(book?.uid.orEmpty(), name)
                            answered()
                        }
                    },
                    onDelete = {
                        scope.launch {
                            books = Core.bookDelete(book?.uid.orEmpty())
                            book = null
                            answered()
                            screen = Screen.BOOKS
                        }
                    },
                )
                Screen.SCAN -> ScanScreen(
                    view = scanView,
                    save = saveResult,
                    onBack = { scope.launch { leaveScan() } },
                    onError = { id ->
                        when (id) {
                            "check" -> scope.launch { checkDiagrams() }
                            "cancel" -> scope.launch { leaveScan() }
                            else -> { photoSheet = true }
                        }
                    },
                    onRetake = { photoSheet = true },
                    onDiagram = { n -> scope.launch { openFix(n) } },
                    onBook = { uid -> scope.launch { scanView = Core.scanSet("book_uid", uid) } },
                    onNewBook = { name -> scope.launch { scanView = Core.scanSet("new_book", name) } },
                    onPage = { page -> scope.launch { scanView = Core.scanSet("page", page) } },
                    onTask = { id -> scope.launch { scanView = Core.scanSet("task", id) } },
                    onTaskText = { text -> scope.launch { scanView = Core.scanSet("task_text", text) } },
                    onPrimary = { id ->
                        scope.launch {
                            if (id == "check") checkDiagrams() else savePage(false)
                        }
                    },
                    onReplace = { scope.launch { savePage(true) } },
                    onKeep = { saveResult = null },
                    onSolve = { scope.launch { openExercise(saveResult?.pageUid.orEmpty()) } },
                    onLater = {
                        endScan()
                        screen = Screen.BOOKS
                    },
                )
                Screen.FIX -> FixScreen(
                    view = fix,
                    onBack = { scope.launch { backFromFix() } },
                    onSquare = { square -> scope.launch { fix = Core.scanSquare(square) } },
                    onPiece = { id -> scope.launch { fix = Core.scanPiece(id) } },
                    onTurn = { colour -> scope.launch { fix = Core.scanTurn(fix?.n ?: 0, colour) } },
                    onLeave = { scope.launch { fix = Core.scanLeave(fix?.n ?: 0) } },
                    onNext = { scope.launch { nextFix() } },
                )
                Screen.EXERCISE -> ExerciseScreen(
                    view = exercise,
                    boardKnown = eboardStatus?.known == true,
                    onSetup = { scope.launch { openSetup() } },
                    onBack = { scope.launch { leaveExercise() } },
                    onMove = { uci ->
                        scope.launch {
                            exercise = Core.exerciseMove(uci)
                            answered()
                        }
                    },
                    onStep = { delta -> scope.launch { exercise = Core.exerciseStep(delta) } },
                    onMark = { right ->
                        scope.launch {
                            exercise = Core.exerciseMark(right)
                            answered()
                        }
                    },
                    onSkip = {
                        scope.launch {
                            exercise = Core.exerciseSkip()
                            answered()
                        }
                    },
                    onShow = { scope.launch { exercise = Core.exerciseShow() } },
                    onNext = {
                        scope.launch {
                            exercise = Core.exerciseNext()
                            answered()
                        }
                    },
                    onScan = { page ->
                        photoPage = page
                        photoSheet = true
                    },
                    onBooks = {
                        exercise = null
                        screen = Screen.BOOKS
                    },
                )
                Screen.PLAY -> PlayScreen(
                    setup = playSetup,
                    view = playState,
                    error = playError,
                    boardLine = boardLine,
                    onBack = { screen = playBack },
                    backLabel = if (playBack == Screen.TODAY) "Back to Today" else "Back to Train",
                    onStart = { opponent, clock, rated, friend, level, colour ->
                        scope.launch { startPlay(opponent, clock, rated, friend, level, colour) }
                    },
                    onContinue = { scope.launch { continuePlay() } },
                    onConnectLichess = { scope.launch { connectLichess() } },
                    onStopLooking = { scope.launch { playState = Core.playStop() } },
                    onMove = { uci -> scope.launch { playState = Core.playMove(uci) } },
                    onAction = { id -> scope.launch { playState = Core.playAction(id) } },
                    onOffer = { kind, accept -> scope.launch { playState = Core.playOffer(kind, accept) } },
                    onOpenGame = { id -> scope.launch { openGame(id) } },
                    onNewGame = { scope.launch { newPlayGame() } },
                    onChessCom = { scope.launch { playChessCom() } },
                    onBoardLine = { boardLineTap() },
                    onRecord = { scope.launch { openRecord() } },
                )
                Screen.SETUP -> SetupScreen(
                    view = setup,
                    boardLine = boardLine,
                    onBack = { scope.launch { leaveSetup() } },
                    onButton = { id -> scope.launch { setupButton(id) } },
                    onBoardLine = { boardLineTap() },
                )
                Screen.RECORD -> RecordScreen(
                    start = recordStart,
                    view = record,
                    end = recordEnd,
                    saved = recordSaved,
                    boardLine = boardLine,
                    onBack = { scope.launch { leaveRecord() } },
                    onSide = { side -> scope.launch { showRecordStart(Core.recordSet("side", side)) } },
                    onOpponent = { name -> scope.launch { showRecordStart(Core.recordSet("opponent", name)) } },
                    onStart = { scope.launch { showRecord(Core.recordBegin()) } },
                    onMove = { uci -> scope.launch { showRecord(Core.recordMove(uci)) } },
                    onTakeBack = { scope.launch { showRecord(Core.recordTakeback()) } },
                    onEnd = { scope.launch { recordEnd = Core.recordEnd() } },
                    onSave = { result -> scope.launch { saveRecord(result) } },
                    onKeep = { recordEnd = null },
                    onOpenGame = { id ->
                        scope.launch {
                            recordSaved = null
                            record = null
                            openGame(id)
                        }
                    },
                    onBackToTrain = {
                        recordSaved = null
                        record = null
                        screen = Screen.TRAIN
                    },
                    onConnect = { Pegasus.connect(this@MainActivity) },
                    onBoardLine = { boardLineTap() },
                )
                Screen.OWN -> OwnScreen(
                    view = own,
                    onBack = { scope.launch { showOwn(Core.ownBack()) } },
                    onMove = { uci -> scope.launch { showOwn(Core.ownMove(uci)) } },
                    onSquare = { square -> scope.launch { showOwn(Core.ownSquare(square)) } },
                    onButton = { id -> scope.launch { showOwn(Core.ownButton(id)) } },
                    onRow = { key -> scope.launch { showOwn(Core.ownRow(key)) } },
                    boardLine = boardLine,
                    onBoardLine = { boardLineTap() },
                )
                Screen.DONE -> sessionDone?.let { finished ->
                    SessionDoneScreen(
                        done = finished,
                        moreLabel = moreLabel.ifEmpty { null },
                        onMore = { scope.launch { morePuzzles() } },
                        onBack = { backToToday() },
                    )
                }
            }

            BackHandler(enabled = screen == Screen.TYPE || screen == Screen.SYNC) {
                if (screen == Screen.TYPE) joinError = null
                screen = if (screen == Screen.TYPE) Screen.JOIN else Screen.TODAY
            }

            BackHandler(
                enabled = screen == Screen.GAMES || screen == Screen.GAME || screen == Screen.PLAN ||
                    screen == Screen.PROGRESS || screen == Screen.REVIEW,
            ) {
                when (screen) {
                    Screen.GAME -> {
                        game = null
                        gameCategories = null
                        screen = gameBack
                    }
                    Screen.REVIEW -> screen = Screen.PROGRESS
                    else -> screen = Screen.TODAY
                }
            }

            BackHandler(
                enabled = screen == Screen.TRAIN || screen == Screen.DRILL || screen == Screen.PUZZLES ||
                    screen == Screen.ENDGAMES || screen == Screen.DONE || screen == Screen.PLAY,
            ) {
                trainBack()
            }

            BackHandler(
                enabled = screen == Screen.BOOKS || screen == Screen.BOOK || screen == Screen.SCAN ||
                    screen == Screen.FIX || screen == Screen.EXERCISE,
            ) {
                scope.launch { booksBack() }
            }

            BackHandler(enabled = screen == Screen.OWN) { scope.launch { showOwn(Core.ownBack()) } }

            // Android back on the setup goes to the exercise; on a recording, to Train's Play.
            BackHandler(enabled = screen == Screen.SETUP || screen == Screen.RECORD) {
                scope.launch { if (screen == Screen.SETUP) leaveSetup() else leaveRecord() }
            }

            if (photoSheet) {
                PhotoSheet(
                    onTake = {
                        photoSheet = false
                        scansDir.mkdirs()
                        takePhoto.launch(FileProvider.getUriForFile(this@MainActivity, "$packageName.scans", photoFile))
                    },
                    onChoose = {
                        photoSheet = false
                        choosePhoto.launch("image/*")
                    },
                    onDismiss = { photoSheet = false },
                )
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
