package com.blunderprint.app

import android.content.Context
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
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

    private val dispatcher = Executors.newSingleThreadExecutor { Thread(it, "python") }.asCoroutineDispatcher()
    private val scope = CoroutineScope(SupervisorJob() + dispatcher)
    private val main = Handler(Looper.getMainLooper())

    /** The Python modules by name, imported on first use. Only the Python thread touches this. */
    private val modules = HashMap<String, PyObject>()

    /** Python reports join progress through this (it calls progress.update(done, total)). */
    fun interface Progress {
        fun update(done: Int, total: Int)
    }

    /** Starts Python and the core. Call once, from App.onCreate. */
    fun init(context: Context) {
        if (!Python.isStarted()) Python.start(AndroidPlatform(context.applicationContext))
        val app = context.applicationContext
        // The app's Stockfish: packed as libstockfish.so, so Android unpacks it where it may be started.
        val engine = File(app.applicationInfo.nativeLibraryDir, "libstockfish.so").absolutePath
        scope.launch {
            val state = parseState(call(MOBILE, "start", app.filesDir.absolutePath, KeystoreSecrets(app), engine))
            if (state.connected) SyncWorker.schedule(app)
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

    /** [session] true is Train 10 min; false is the free Drill. */
    suspend fun drillStart(session: Boolean): DrillView = parseDrill(call(TRAIN, "drill_start", session))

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

    /**
     * Calls a function of one of the core's phone modules on the Python thread and returns its JSON answer.
     * [module] is one of the dotted names above.
     */
    private suspend fun call(module: String, name: String, vararg args: Any?): String = withContext(dispatcher) {
        val target = modules.getOrPut(module) { Python.getInstance().getModule(module) }
        target.callAttr(name, *args).toString()
    }
}
