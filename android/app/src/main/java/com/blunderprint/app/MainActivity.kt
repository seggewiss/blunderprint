package com.blunderprint.app

import android.content.Intent
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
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
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.blunderprint.app.SyncScreen as SyncState
import com.blunderprint.app.ui.BackgroundColor
import com.blunderprint.app.ui.BlunderprintTheme
import com.blunderprint.app.ui.ConfirmDialog
import com.blunderprint.app.ui.DownloadScreen
import com.blunderprint.app.ui.DrillScreen
import com.blunderprint.app.ui.EndgamesScreen
import com.blunderprint.app.ui.GameScreen
import com.blunderprint.app.ui.GamesScreen
import com.blunderprint.app.ui.JoinScreen
import com.blunderprint.app.ui.JoinVariant
import com.blunderprint.app.ui.PlanScreen
import com.blunderprint.app.ui.PlayScreen
import com.blunderprint.app.ui.ProgressColor
import com.blunderprint.app.ui.PuzzlesScreen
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
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch

/** The screens of the phone app. */
private enum class Screen { JOIN, TYPE, DOWNLOADING, TODAY, SYNC, TRAIN, DRILL, PUZZLES, ENDGAMES, DONE, GAMES, GAME, PLAN, PLAY }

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
        if (intent.getStringExtra(EXTRA_OPEN) == OPEN_PLAY) playRequests.value++
    }

    companion object {
        /** The intent extra that names the screen to open from a notification, and its value for Play. */
        const val EXTRA_OPEN = "open"
        const val OPEN_PLAY = "play"

        /** Counts the taps on the Play notification while the app is open; each one opens the Play screen. */
        val playRequests = MutableStateFlow(0)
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
        var gameCategories by remember { mutableStateOf<GameCategories?>(null) }
        var gameSaved by remember { mutableStateOf("") }                  // the core's "Saved" after a note
        var plan by remember { mutableStateOf<PlanView?>(null) }
        var analysis by remember { mutableStateOf<AnalysisSettings?>(null) }

        // The Pegasus (the board line and its card), the Lichess sign-in, the Chess.com hand-off and Play.
        var eboardStatus by remember { mutableStateOf<EboardStatus?>(null) }
        var eboardSettings by remember { mutableStateOf<EboardSettings?>(null) }
        var handoff by remember { mutableStateOf<EboardHandoff?>(null) }
        var lichess by remember { mutableStateOf<LichessSettings?>(null) }
        var lichessError by remember { mutableStateOf<String?>(null) }
        var playSetup by remember { mutableStateOf<PlaySetup?>(null) }
        var playState by remember { mutableStateOf<PlayView?>(null) }
        var playError by remember { mutableStateOf<String?>(null) }
        val boardLine = eboardStatus?.takeIf { it.known }?.line  // shown under a board screen once a board was connected
        val boardTick by Pegasus.changes.collectAsState()
        val playRequest by playRequests.collectAsState()
        val seenPlayRequest = remember { playRequests.value }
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

        // An answer, attempt or finished session is written to the phone's log: a sync round soon.
        fun answered() = SyncWorker.soon(this@MainActivity)

        // The Session done screen. Train 10 min joins the drill's summary and the puzzles' with " · ".
        fun showDone(heading: String, summary: String, logged: String, more: String) {
            val parts = if (puzzleTrain) listOf(drillSummary, summary) else listOf(summary)
            sessionDone = SessionDone(
                heading = heading,
                summary = parts.filter { it.isNotEmpty() }.joinToString(" · "),
                logged = logged.ifEmpty { drillLogged },
            )
            moreLabel = if (puzzleTrain) "" else more
            screen = Screen.DONE
        }

        // A puzzle answer: a finished session goes to the Session done screen, anything else is shown.
        fun applyPuzzle(view: PuzzleView) {
            if (view.state == "done") {
                puzzle = null
                showDone(view.heading, view.summary, view.logged, view.moreLabel)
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
            val message = Core.drillLeave()
            answered()
            drill = null
            if (drillTrain) {
                drillTrain = false
                sessionDone = SessionDone(heading = "Session ended", summary = "", logged = message)
                moreLabel = ""
                screen = Screen.DONE
            } else if (fromPlan) {
                fromPlan = false
                plan = Core.planScreen()
                screen = Screen.PLAN
            } else {
                trainNotice = message
                screen = Screen.TRAIN
            }
        }

        // Next card. After the last card of Train 10 min the drill's summary is kept and the puzzles start.
        suspend fun nextCard() {
            val view = Core.drillNext()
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
            showDone(finished.heading, finished.summary, finished.logged, more)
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

        // Opens a game (at its first mistake of yours, or at the start); its note and progress start empty.
        suspend fun openGame(id: Int) {
            gameSaved = ""
            gameProgress = null
            gameError = null
            game = Core.gameOpen(id)
            screen = Screen.GAME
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

        // The board line under a board screen: the board's settings when it's connected, else connecting to it.
        fun boardLineTap() {
            if (eboardStatus?.connected == true) screen = Screen.SYNC else Pegasus.connect(this@MainActivity)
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
                else -> Unit
            }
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
                Screen.PLAY -> screen = Screen.TRAIN
                Screen.DRILL -> scope.launch { leaveDrill() }
                Screen.PUZZLES -> if (puzzle == null) puzzlesBack() else scope.launch { endPuzzles() }
                Screen.ENDGAMES -> if (endgame == null) screen = Screen.TRAIN else scope.launch { leaveEndgame() }
                Screen.DONE -> backToToday()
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
                else -> Unit
            }
        }

        // The Pegasus's line and, on the Settings screen, its card reload when the board changes.
        LaunchedEffect(boardTick) {
            eboardStatus = Core.eboardStatus()
            if (screen == Screen.SYNC) eboardSettings = Core.eboardSettings()
        }

        // The position of the open board screen goes to the Pegasus: its lights show the move to copy.
        val shown: BoardShown? = when (screen) {
            Screen.DRILL -> drill?.board?.let { BoardShown(it.fen, drill?.turn?.last.orEmpty(), it.legal.isNotEmpty()) }
            Screen.PUZZLES -> puzzle?.board?.let {
                BoardShown(it.fen, puzzle?.turn?.last.orEmpty(), it.legal.isNotEmpty())
            }
            Screen.ENDGAMES -> endgame?.board?.let { BoardShown(it.fen, "", it.legal.isNotEmpty()) }
            Screen.PLAY -> playState?.board?.let { BoardShown(it.fen, "", it.legal.isNotEmpty()) }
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

        // The screen stays on while a card, puzzle or endgame is shown.
        val keepOn = screen == Screen.DRILL || screen == Screen.PUZZLES || screen == Screen.ENDGAMES ||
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
                    onTrain = { screen = Screen.TRAIN },
                    onGames = { screen = Screen.GAMES },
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
                    handoff = handoff,
                    onPlay = { screen = Screen.PLAY },
                    onTakeBack = { scope.launch { takeBoardBack() } },
                    onToday = { screen = Screen.TODAY },
                    onGames = { screen = Screen.GAMES },
                    onPlan = { screen = Screen.PLAN },
                )
                Screen.DRILL -> DrillScreen(
                    view = drill,
                    checking = drillChecking,
                    categories = categories,
                    onMove = { uci -> scope.launch { moveDrill(uci) } },
                    onStep = { delta -> scope.launch { drill = Core.drillStep(delta) } },
                    onShow = { which -> scope.launch { drill = Core.drillShow(which) } },
                    onSkip = { scope.launch { drill = Core.drillSkip(); answered() } },
                    onNext = { scope.launch { nextCard() } },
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
                        screen = Screen.GAMES
                    },
                    onMenu = { id -> scope.launch { gameMenu(id) } },
                    onStep = { delta -> scope.launch { game = Core.gameStep(delta) } },
                    onGoto = { ply -> scope.launch { game = Core.gameGoto(ply) } },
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
                )
                Screen.PLAN -> PlanScreen(
                    plan = plan,
                    onFocus = { action -> scope.launch { planFocus(action) } },
                    onTick = { id, date, done -> scope.launch { tickPlan(id, date, done) } },
                    onToday = { screen = Screen.TODAY },
                    onTrain = { screen = Screen.TRAIN },
                    onGames = { screen = Screen.GAMES },
                )
                Screen.PLAY -> PlayScreen(
                    setup = playSetup,
                    view = playState,
                    error = playError,
                    boardLine = boardLine,
                    onBack = { screen = Screen.TRAIN },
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

            BackHandler(enabled = screen == Screen.GAMES || screen == Screen.GAME || screen == Screen.PLAN) {
                if (screen == Screen.GAME) {
                    game = null
                    gameCategories = null
                    screen = Screen.GAMES
                } else {
                    screen = Screen.TODAY
                }
            }

            BackHandler(
                enabled = screen == Screen.TRAIN || screen == Screen.DRILL || screen == Screen.PUZZLES ||
                    screen == Screen.ENDGAMES || screen == Screen.DONE || screen == Screen.PLAY,
            ) {
                trainBack()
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
