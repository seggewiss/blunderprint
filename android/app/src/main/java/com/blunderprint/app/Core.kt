package com.blunderprint.app

import android.content.Context
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.util.concurrent.Executors

/**
 * The Python core, called from Kotlin.
 *
 * All Python runs on one thread ("python"). Every suspend function switches to it, so callers can use
 * them from any coroutine. Answers are JSON, parsed by the functions in Json.kt.
 */
object Core {
    private const val MOBILE = "blunderprint.mobile"
    private const val TRAIN = "blunderprint.mobile_train"
    private const val PUZZLES = "blunderprint.mobile_puzzles"
    private const val ENDGAMES = "blunderprint.mobile_endgames"
    private const val GAMES = "blunderprint.mobile_games"
    private const val PLAN = "blunderprint.mobile_plan"
    private const val ANALYSIS = "blunderprint.mobile_analysis"
    private const val EBOARD = "blunderprint.mobile_eboard"
    private const val LICHESS = "blunderprint.mobile_lichess"
    private const val PLAY = "blunderprint.mobile_play"

    private val dispatcher = Executors.newSingleThreadExecutor { Thread(it, "python") }.asCoroutineDispatcher()
    // A game's analysis takes half a minute; it runs here so the screens' calls on "python" never wait for it.
    private val analysisDispatcher =
        Executors.newSingleThreadExecutor { Thread(it, "python-analysis") }.asCoroutineDispatcher()
    private val scope = CoroutineScope(SupervisorJob() + dispatcher)
    private val main = Handler(Looper.getMainLooper())

    /** The Python modules by name, imported on first use. Only the Python thread touches this. */
    private val modules = HashMap<String, PyObject>()

    /** Python reports join progress through this (it calls progress.update(done, total)). */
    fun interface Progress {
        fun update(done: Int, total: Int)
    }

    /** Python reports a game analysis's progress through this (it calls progress.report(text)). */
    fun interface TextProgress {
        fun report(text: String)
    }

    /** Starts Python and the core. Call once, from App.onCreate. */
    fun init(context: Context) {
        if (!Python.isStarted()) Python.start(AndroidPlatform(context.applicationContext))
        val app = context.applicationContext
        // The app's Stockfish: packed as libstockfish.so, so Android unpacks it where it may be started.
        val engine = File(app.applicationInfo.nativeLibraryDir, "libstockfish.so").absolutePath
        scope.launch {
            val state = parseState(call(MOBILE, "start", app.filesDir.absolutePath, KeystoreSecrets(app), engine))
            if (state.connected) {
                SyncWorker.schedule(app)
                AnalysisWorker.scheduleIfEnabled(app)
            }
        }
    }

    /** The name shown for this phone: the phone's Settings name, or the maker and model. */
    fun deviceName(context: Context): String {
        val name = Settings.Global.getString(context.contentResolver, Settings.Global.DEVICE_NAME)
        return if (name.isNullOrBlank()) "${Build.MANUFACTURER} ${Build.MODEL}" else name
    }

    suspend fun state(): AppState = parseState(call(MOBILE, "state"))

    suspend fun parse(scanned: String): JoinTarget = parseTarget(call(MOBILE, "parse", scanned))

    /** Joins the library at [address] with [code]. [onProgress] runs on the main thread. */
    suspend fun join(
        address: String,
        code: String,
        name: String,
        onProgress: (done: Int, total: Int) -> Unit,
    ): JoinResult {
        val progress = Progress { done, total -> main.post { onProgress(done, total) } }
        return parseJoin(call(MOBILE, "join", address, code, name, progress))
    }

    suspend fun syncRound(): RoundResult = parseRound(call(MOBILE, "sync_round"))

    /** How many changes made on this phone wait to go out. */
    suspend fun pending(): Int = JSONObject(call(MOBILE, "changes")).optInt("pending")

    suspend fun syncScreen(refresh: Boolean): SyncScreen = parseScreen(call(MOBILE, "sync_screen", refresh))

    suspend fun remove(deviceId: String): SyncScreen = parseScreen(call(MOBILE, "remove", deviceId))

    suspend fun stop(): AppState = parseState(call(MOBILE, "stop"))

    suspend fun today(): Today = parseToday(call(MOBILE, "today"))

    suspend fun tick(taskId: Int, done: Boolean): Today = parseToday(call(MOBILE, "tick", taskId, done))

    // ---- Train (blunderprint.mobile_train): the Drill

    suspend fun trainScreen(): TrainMenu = parseTrainMenu(call(TRAIN, "train_screen"))

    /** [session] true is Train 10 min; false is the free Drill. [category] "" is every due card; else that mistake kind. */
    suspend fun drillStart(session: Boolean, category: String = ""): DrillView =
        parseDrill(call(TRAIN, "drill_start", session, category))

    suspend fun drillView(): DrillView = parseDrill(call(TRAIN, "drill_view"))

    suspend fun drillMove(uci: String): DrillView = parseDrill(call(TRAIN, "drill_move", uci))

    suspend fun drillContinue(): DrillView = parseDrill(call(TRAIN, "drill_continue"))

    suspend fun drillStep(delta: Int): DrillView = parseDrill(call(TRAIN, "drill_step", delta))

    /** [which] is "move" or "yours". */
    suspend fun drillShow(which: String): DrillView = parseDrill(call(TRAIN, "drill_show", which))

    suspend fun drillSkip(): DrillView = parseDrill(call(TRAIN, "drill_skip"))

    suspend fun drillNext(): DrillView = parseDrill(call(TRAIN, "drill_next"))

    /** Leaves the drill and logs its session; returns the words of the log. */
    suspend fun drillLeave(): String = parseMessage(call(TRAIN, "drill_leave"))

    /** Runs one action of the "Wrong card?" sheet, by its id. */
    suspend fun drillWrong(actionId: String): DrillView = parseDrill(call(TRAIN, "drill_wrong", actionId))

    suspend fun drillUndo(): DrillView = parseDrill(call(TRAIN, "drill_undo"))

    suspend fun drillCategories(): Categories = parseCategories(call(TRAIN, "drill_categories"))

    suspend fun drillSetCategory(category: String): DrillView =
        parseDrill(call(TRAIN, "drill_set_category", category))

    suspend fun drillPgn(): Pgn = parsePgn(call(TRAIN, "drill_pgn"))

    suspend fun drillIncludeAll(on: Boolean): DrillView = parseDrill(call(TRAIN, "drill_include_all", on))

    // ---- Puzzles (blunderprint.mobile_puzzles)

    suspend fun puzzlesScreen(): PuzzlesSetup = parsePuzzlesSetup(call(PUZZLES, "puzzles_screen"))

    /** [difficulty] is one of the setup's keys; [train] true is Train 10 min's puzzles. */
    suspend fun puzzlesStart(theme: String, difficulty: String, train: Boolean): PuzzleView =
        parsePuzzle(call(PUZZLES, "puzzles_start", theme, difficulty, train))

    suspend fun puzzlesView(): PuzzleView = parsePuzzle(call(PUZZLES, "puzzles_view"))

    suspend fun puzzlesMove(uci: String): PuzzleView = parsePuzzle(call(PUZZLES, "puzzles_move", uci))

    suspend fun puzzlesContinue(): PuzzleView = parsePuzzle(call(PUZZLES, "puzzles_continue"))

    suspend fun puzzlesSkip(): PuzzleView = parsePuzzle(call(PUZZLES, "puzzles_skip"))

    suspend fun puzzlesNext(): PuzzleView = parsePuzzle(call(PUZZLES, "puzzles_next"))

    suspend fun puzzlesStep(delta: Int): PuzzleView = parsePuzzle(call(PUZZLES, "puzzles_step", delta))

    /** [which] is "move" or "yours". */
    suspend fun puzzlesShow(which: String): PuzzleView = parsePuzzle(call(PUZZLES, "puzzles_show", which))

    /** Ends the session (×): the done words. */
    suspend fun puzzlesEnd(): SessionDone = parseDone(call(PUZZLES, "puzzles_end"))

    /** Five more puzzles, the same way as the session before. */
    suspend fun puzzlesMore(): PuzzleView = parsePuzzle(call(PUZZLES, "puzzles_more"))

    suspend fun puzzlesPgn(): Pgn = parsePgn(call(PUZZLES, "puzzles_pgn"))

    // ---- Endgames (blunderprint.mobile_endgames)

    suspend fun endgamesScreen(): EndgamesMenu = parseEndgamesMenu(call(ENDGAMES, "endgames_screen"))

    /** [topic] is a topic's id, or "" for the first topic not yet mastered. */
    suspend fun endgamesStart(topic: String): EndgameView = parseEndgame(call(ENDGAMES, "endgames_start", topic))

    suspend fun endgamesView(): EndgameView = parseEndgame(call(ENDGAMES, "endgames_view"))

    suspend fun endgamesMove(uci: String): EndgameView = parseEndgame(call(ENDGAMES, "endgames_move", uci))

    suspend fun endgamesContinue(): EndgameView = parseEndgame(call(ENDGAMES, "endgames_continue"))

    suspend fun endgamesTakeback(): EndgameView = parseEndgame(call(ENDGAMES, "endgames_takeback"))

    suspend fun endgamesPlayon(): EndgameView = parseEndgame(call(ENDGAMES, "endgames_playon"))

    suspend fun endgamesHint(): EndgameView = parseEndgame(call(ENDGAMES, "endgames_hint"))

    suspend fun endgamesGiveup(): EndgameView = parseEndgame(call(ENDGAMES, "endgames_giveup"))

    suspend fun endgamesAgain(): EndgameView = parseEndgame(call(ENDGAMES, "endgames_again"))

    suspend fun endgamesNext(): EndgameView = parseEndgame(call(ENDGAMES, "endgames_next"))

    /** Done for today: returns the words of the log. */
    suspend fun endgamesDone(): String = parseMessage(call(ENDGAMES, "endgames_done"))

    // ---- Games (blunderprint.mobile_games)

    /** [show] is "all", "count" or "other"; [query] is the search text ("" for none). */
    suspend fun gamesScreen(show: String, query: String): GamesList =
        parseGamesList(call(GAMES, "games_screen", show, query))

    suspend fun gamesSync(): GamesSync = parseGamesSync(call(GAMES, "games_sync"))

    suspend fun gameActions(gameId: Int): GameActions =
        parseGameActions(call(GAMES, "game_actions", gameId), gameId)

    /** Runs one action of the actions sheet, by its id (not "open": that is [gameOpen]). */
    suspend fun gameAction(gameId: Int, action: String): GameActionResult =
        parseGameActionResult(call(GAMES, "game_action", gameId, action))

    suspend fun gameOpen(gameId: Int): GameView = parseGameView(call(GAMES, "game_open", gameId))

    /** [delta] is "start", "back", "forward" or "end". */
    suspend fun gameStep(delta: String): GameView = parseGameView(call(GAMES, "game_step", delta))

    suspend fun gameGoto(ply: Int): GameView = parseGameView(call(GAMES, "game_goto", ply))

    suspend fun gameFlip(): GameView = parseGameView(call(GAMES, "game_flip"))

    /** Saves the notes of the open game; returns the core's "saved" word. */
    suspend fun gameNotes(text: String): String = parseSaved(call(GAMES, "game_notes", text))

    suspend fun gameHideEngine(on: Boolean): GameView = parseGameView(call(GAMES, "game_hide_engine", on))

    suspend fun gameCategories(ply: Int): GameCategories = parseGameCategories(call(GAMES, "game_categories", ply))

    suspend fun gameSetCategory(ply: Int, category: String): GameView =
        parseGameView(call(GAMES, "game_set_category", ply, category))

    /** The PGN of the open game, and its name for the share sheet. */
    suspend fun gamePgn(): Pgn = parsePgn(call(GAMES, "game_pgn"))

    /** Analyses the open game now, on the phone; [onReport] gets the progress text. */
    /**
     * Analyses the open game now: the half minute of work on the analysis thread, then the save on the main one.
     * Returns the game's view and the words of what went wrong ("" when it went well).
     */
    suspend fun gameAnalyse(onReport: (String) -> Unit): Pair<GameView, String> {
        val run = JSONObject(callOn(analysisDispatcher, GAMES, "game_analyse", textProgress(onReport)))
        val error = when {
            run.has("error") -> "Couldn't analyse the game. " + run.optString("text")
            !run.optBoolean("ok") -> "Couldn't analyse the game."
            else -> ""
        }
        return parseGameView(call(GAMES, "game_analysed")) to error
    }

    // ---- Plan (blunderprint.mobile_plan)

    suspend fun planScreen(): PlanView = parsePlan(call(PLAN, "plan_screen"))

    /** Ticks a task of [date] (the day's "2026-12-21"); the answer is the plan with its toast. */
    suspend fun planTick(taskId: Int, date: String, done: Boolean): PlanView =
        parsePlan(call(PLAN, "plan_tick", taskId, date, done))

    // ---- Analysis (blunderprint.mobile_analysis)

    suspend fun analysisSettings(): AnalysisSettings = parseAnalysisSettings(call(ANALYSIS, "analysis_settings"))

    suspend fun analysisEnable(on: Boolean): AnalysisSettings =
        parseAnalysisSettings(call(ANALYSIS, "analysis_enable", on))

    /** How many games wait for analysis, counting only those in the library for at least [grace] minutes. */
    suspend fun analysisPending(grace: Int): List<Int> {
        val ids = JSONObject(call(ANALYSIS, "analysis_pending", grace)).optJSONArray("ids") ?: return emptyList()
        return (0 until ids.length()).map { ids.getInt(it) }
    }

    /** Python's progress object for a background analysis: report(text), and cancelled() once [stopped] says so. */
    class AnalysisProgress(private val onReport: (String) -> Unit, private val stopped: () -> Boolean) {
        fun report(text: String) = onReport(text)
        fun cancelled(): Boolean = stopped()
    }

    /** Result of one game's background analysis: [ok] when it's ready to save, [stopped] when the charger went. */
    /** One game's run: [stopped] when the charger was pulled, [engineFailed] when Stockfish died (the run ends). */
    data class GameRun(val ok: Boolean, val stopped: Boolean, val engineFailed: Boolean = false)

    /** Analyses one game in memory on the analysis thread, so the app's screens never wait for it. */
    suspend fun analysisGame(id: Int, number: Int, games: Int, progress: AnalysisProgress): GameRun {
        val o = JSONObject(callOn(analysisDispatcher, ANALYSIS, "analysis_game", id, progress, number, games))
        return GameRun(o.optBoolean("ok"), o.optBoolean("stopped"), o.optBoolean("engine_failed") || o.has("error"))
    }

    /** Saves a game's analysis unless another device analysed it meanwhile (run a sync round first). */
    suspend fun analysisSave(id: Int): Boolean = JSONObject(call(ANALYSIS, "analysis_save", id)).optBoolean("saved")

    /** Records the run for the Analysis card's status line. */
    suspend fun analysisFinish(analysed: Int, skipped: Int) {
        call(ANALYSIS, "analysis_finish", analysed, skipped)
    }

    // ---- Electronic board (blunderprint.mobile_eboard): the Pegasus. Kotlin moves the bytes (Pegasus.kt).

    suspend fun eboardSession(): EboardSession = parseEboardSession(call(EBOARD, "eboard_session"))

    /** Reports a connection [state] ("searching", "connected", "lost", ...) with the board's [name]; the answer is the status line. */
    suspend fun eboardConnection(state: String, name: String = "", detail: String = ""): EboardStatus =
        parseEboardStatus(call(EBOARD, "eboard_connection", state, name, detail))

    /** One notification's bytes, as hex. The answer says whether the position came and whether a move may be complete. */
    suspend fun eboardFeed(hex: String): EboardFeed = parseEboardFeed(call(EBOARD, "eboard_feed", hex))

    /** After the board settles: the move it made ("" for none). */
    suspend fun eboardDetect(): EboardDetect = parseEboardDetect(call(EBOARD, "eboard_detect"))

    /** The position on the screen: [fen] "" when no board screen is open, which turns the lights off. */
    suspend fun eboardPosition(fen: String, lastMove: String, interactive: Boolean): EboardLeds =
        parseEboardLeds(call(EBOARD, "eboard_position", fen, lastMove, interactive))

    suspend fun eboardStatus(): EboardStatus = parseEboardStatus(call(EBOARD, "eboard_status"))

    suspend fun eboardSettings(): EboardSettings = parseEboardSettings(call(EBOARD, "eboard_settings"))

    suspend fun eboardRemember(address: String, name: String) {
        call(EBOARD, "eboard_remember", address, name)
    }

    suspend fun eboardForget(): EboardSettings = parseEboardSettings(call(EBOARD, "eboard_forget"))

    suspend fun eboardHandoff(on: Boolean): EboardHandoff = parseEboardHandoff(call(EBOARD, "eboard_handoff", on))

    // ---- Lichess sign-in (blunderprint.mobile_lichess)

    suspend fun lichessSettings(): LichessSettings = parseLichessSettings(call(LICHESS, "lichess_settings"))

    /** Starts the sign-in on Lichess's page; the answer is the url to open in the browser. */
    suspend fun lichessConnect(): String = JSONObject(call(LICHESS, "lichess_connect")).optString("url")

    suspend fun lichessPoll(): LichessPoll = parseLichessPoll(call(LICHESS, "lichess_poll"))

    suspend fun lichessStop(): LichessSettings = parseLichessSettings(call(LICHESS, "lichess_stop"))

    suspend fun lichessDisconnect(): LichessSettings = parseLichessSettings(call(LICHESS, "lichess_disconnect"))

    // ---- Play on Lichess (blunderprint.mobile_play)

    suspend fun playScreen(): PlaySetup = parsePlaySetup(call(PLAY, "play_screen"))

    /** Continues the Lichess game that's still going on (the setup's "Continue it"). */
    suspend fun playResume(): PlayView = parsePlayView(call(PLAY, "play_resume"))

    /** Starts a game. [opponent] is "seek", "friend" or "ai"; [clock] like "15+10"; [colour] an id of the setup's colours. */
    suspend fun playStart(
        opponent: String,
        clock: String,
        rated: Boolean,
        friend: String,
        level: Int,
        colour: String,
    ): PlayView {
        val options = JSONObject()
            .put("opponent", opponent)
            .put("clock", clock)
            .put("rated", rated)
            .put("friend", friend)
            .put("level", level)
            .put("colour", colour)
        return parsePlayView(call(PLAY, "play_start", options.toString()))
    }

    suspend fun playView(): PlayView = parsePlayView(call(PLAY, "play_view"))

    suspend fun playMove(uci: String): PlayView = parsePlayView(call(PLAY, "play_move", uci))

    /** A button under the game, by its id ("draw", "resign", "abort", "claim"). */
    suspend fun playAction(id: String): PlayView = parsePlayView(call(PLAY, "play_action", id))

    /** Accepts or declines an offer of [kind] ("draw" or "takeback"). */
    suspend fun playOffer(kind: String, accept: Boolean): PlayView = parsePlayView(call(PLAY, "play_offer", kind, accept))

    suspend fun playStop(): PlayView = parsePlayView(call(PLAY, "play_stop"))

    suspend fun playNew(): PlayView = parsePlayView(call(PLAY, "play_new"))

    /** The progress object for Python, reporting on the main thread. */
    private fun textProgress(onReport: (String) -> Unit): TextProgress =
        TextProgress { text -> main.post { onReport(text) } }

    /**
     * Calls a function of one of the core's phone modules on the Python thread and returns its JSON answer.
     * [module] is one of the dotted names above.
     */
    private suspend fun call(module: String, name: String, vararg args: Any?): String =
        callOn(dispatcher, module, name, *args)

    private suspend fun callOn(on: CoroutineDispatcher, module: String, name: String, vararg args: Any?): String =
        withContext(on) {
            val target = synchronized(modules) { modules.getOrPut(module) { Python.getInstance().getModule(module) } }
            target.callAttr(name, *args).toString()
        }
}
