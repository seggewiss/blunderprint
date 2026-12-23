package com.blunderprint.app.flow

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.blunderprint.app.Categories
import com.blunderprint.app.Core
import com.blunderprint.app.DrillView
import com.blunderprint.app.PlanAction
import com.blunderprint.app.PuzzleView
import com.blunderprint.app.PuzzlesSetup
import com.blunderprint.app.SessionDone
import com.blunderprint.app.TrainMenu
import com.blunderprint.app.ui.DrillScreen
import com.blunderprint.app.ui.PuzzlesScreen
import com.blunderprint.app.ui.SessionDoneScreen
import com.blunderprint.app.ui.TrainScreen
import com.blunderprint.app.ui.sharePgn
import kotlinx.coroutines.delay

/**
 * Train: its menu, the Drill, the Puzzles, and Train 10 min, which is the one after the other. Only one session of each
 * runs at a time.
 */
class TrainFlow(private val app: AppFlow) {
    var menu by mutableStateOf<TrainMenu?>(null)
    var notice by mutableStateOf<String?>(null)  // what leaving an exercise logged, shown on the menu

    var drill by mutableStateOf<DrillView?>(null)
    var checking by mutableStateOf(false)  // "Checking your move…"
    var categories by mutableStateOf<Categories?>(null)
    private var drillIsTraining = false  // the drill is Train 10 min's
    private var drillSummary = ""        // Train 10 min: the drill's "8 cards, 6 solved"
    private var drillLogged = ""

    var puzzleSetup by mutableStateOf<PuzzlesSetup?>(null)
    var puzzleLoading by mutableStateOf(false)
    var puzzle by mutableStateOf<PuzzleView?>(null)
    private var puzzlesAreTraining = false  // the puzzles are Train 10 min's
    private var fromPlan = false            // the drill or puzzles came from the Plan

    var done by mutableStateOf<SessionDone?>(null)
    var moreLabel by mutableStateOf("")  // "5 more" on the Session done screen, "" if none

    // ---- the Drill

    /** Opens the free Drill: its first card, or the empty state. [category] "" is every due card, else that mistake kind. */
    suspend fun openDrill(category: String = "") {
        notice = null
        drillIsTraining = false
        fromPlan = false
        drill = Core.drillStart(false, category)
        app.screen = Screen.DRILL
    }

    /** One move of the drill. "Checking your move…" shows while Stockfish judges it. */
    suspend fun moveDrill(uci: String) {
        checking = true
        try {
            drill = Core.drillMove(uci)
        } finally {
            checking = false
        }
        app.answered()
    }

    /** The card after Next card or Skip. After Train 10 min's last card its summary is kept and the puzzles start. */
    suspend fun nextCard(view: DrillView) {
        app.answered()
        if (view.next == "puzzles") {
            drillSummary = view.summary
            drillLogged = view.logged
            drill = null
            app.screen = Screen.PUZZLES
            startPuzzles("", "", true)
        } else {
            drill = view
        }
    }

    /** The core's next move, after its delay, when the card says "then". */
    suspend fun continueDrill() {
        val view = drill ?: return
        if (view.thenContinue) {
            delay(view.delayMs)
            drill = Core.drillContinue()
        }
    }

    /**
     * Leaves the drill (×, or back). Train 10 min ends with its words on the Session done screen; the free Drill goes
     * back to the Plan or to Train with what it logged.
     */
    suspend fun leaveDrill() {
        val left = Core.drillLeave()
        app.answered()
        drill = null
        if (drillIsTraining) {
            drillIsTraining = false
            done = left.copy(heading = "Session ended")
            moreLabel = ""
            app.screen = Screen.DONE
        } else if (fromPlan) {
            fromPlan = false
            app.day.loadPlan()
            app.screen = Screen.PLAN
        } else {
            notice = left.logged
            app.screen = Screen.TRAIN
        }
    }

    // ---- the Puzzles

    fun openPuzzleSetup() {
        notice = null
        puzzle = null
        puzzlesAreTraining = false
        app.screen = Screen.PUZZLES
    }

    /** Back from the puzzles' setup: to the Plan when its focus button opened them, else to Train. */
    fun leavePuzzleSetup() {
        app.screen = if (fromPlan) Screen.PLAN else Screen.TRAIN
        fromPlan = false
    }

    /** Starts a puzzle session; [training] is Train 10 min's five on this week's focus. */
    suspend fun startPuzzles(theme: String, difficulty: String, training: Boolean) {
        puzzleLoading = true
        try {
            puzzlesAreTraining = training
            if (!training) forgetDrillSummary()
            showPuzzle(Core.puzzlesStart(theme, difficulty, training))
        } finally {
            puzzleLoading = false
        }
    }

    /** A puzzle answer: a finished session goes to the Session done screen, anything else is shown. */
    fun showPuzzle(view: PuzzleView) {
        if (view.state == "done") {
            puzzle = null
            showDone(SessionDone(view.heading, view.summary, view.logged, view.praise, view.noneSolved), view.moreLabel)
        } else {
            puzzle = view
        }
    }

    /** An answer given to a puzzle: it's in the log, so a sync follows soon. */
    fun answerPuzzle(view: PuzzleView) {
        showPuzzle(view)
        app.answered()
    }

    suspend fun continuePuzzle() {
        val view = puzzle ?: return
        if (view.thenContinue) {
            delay(view.delayMs)
            showPuzzle(Core.puzzlesContinue())
        }
    }

    /** × on the puzzles: the session ends with its words. */
    suspend fun endPuzzles() {
        val more = puzzle?.moreLabel.orEmpty()
        val finished = Core.puzzlesEnd()
        app.answered()
        puzzle = null
        showDone(finished, more)
    }

    /** "5 more": the same kind of session again, from the Session done screen. */
    suspend fun morePuzzles() {
        done = null
        puzzlesAreTraining = false
        app.screen = Screen.PUZZLES
        showPuzzle(Core.puzzlesMore())
    }

    // ---- Train 10 min, and the end of a session

    /** Train 10 min: the drill's due cards first; with none, straight to the puzzles. */
    suspend fun startTraining() {
        notice = null
        drillIsTraining = true
        forgetDrillSummary()
        val view = Core.drillStart(true)
        if (view.next == "puzzles") {
            app.screen = Screen.PUZZLES
            startPuzzles("", "", true)
        } else {
            drill = view
            app.screen = Screen.DRILL
        }
    }

    /** The Plan's focus button: the Drill on that mistake kind, or puzzles on the theme. Back returns to the Plan. */
    suspend fun startFocus(action: PlanAction) {
        when (action.kind) {
            "drill" -> {
                openDrill(action.arg)
                fromPlan = true
            }
            "puzzles" -> {
                fromPlan = true
                app.screen = Screen.PUZZLES
                startPuzzles(action.arg, "", false)
            }
        }
    }

    /** The Session done screen. Train 10 min joins the drill's summary and the puzzles' with " · ". */
    private fun showDone(finished: SessionDone, more: String) {
        val parts = if (puzzlesAreTraining) listOf(drillSummary, finished.summary) else listOf(finished.summary)
        done = finished.copy(
            summary = parts.filter { it.isNotEmpty() }.joinToString(" · "),
            logged = finished.logged.ifEmpty { drillLogged },
        )
        moreLabel = if (puzzlesAreTraining) "" else more
        app.screen = Screen.DONE
    }

    /** Back to Today from the Session done screen: the session is over. */
    fun backToToday() {
        done = null
        forgetDrillSummary()
        puzzlesAreTraining = false
        moreLabel = ""
        app.screen = Screen.TODAY
    }

    private fun forgetDrillSummary() {
        drillSummary = ""
        drillLogged = ""
    }
}

@Composable
fun TrainScreens(app: AppFlow) {
    val train = app.train
    when (app.screen) {
        Screen.TRAIN -> TrainScreen(
            menu = train.menu,
            notice = train.notice,
            onDrill = { app.launch { train.openDrill() } },
            onPuzzles = { train.openPuzzleSetup() },
            onEndgames = { app.endgames.open() },
            onBooks = { app.screen = Screen.BOOKS },
            handoff = app.board.handoff,
            onPlay = { app.play.open(Screen.TRAIN) },
            onTakeBack = { app.board.takeBack() },
            onOwn = { kind -> app.launch { app.own.open(kind, Screen.TRAIN) } },
            onPlace = { app.open(it) },
        )
        Screen.DRILL -> DrillScreen(
            view = train.drill,
            checking = train.checking,
            categories = train.categories,
            onMove = { uci -> app.launch { train.moveDrill(uci) } },
            onStep = { delta -> app.launch { train.drill = Core.drillStep(delta) } },
            onShow = { which -> app.launch { train.drill = Core.drillShow(which) } },
            onSkip = { app.launch { train.nextCard(Core.drillSkip()) } },
            onNext = { app.launch { train.nextCard(Core.drillNext()) } },
            onLeave = { app.back() },
            onWrong = { id -> app.launch { train.drill = Core.drillWrong(id); app.answered() } },
            onOpenCategories = { app.launch { train.categories = Core.drillCategories() } },
            onCategory = { name -> app.launch { train.drill = Core.drillSetCategory(name); app.answered() } },
            onUndo = { app.launch { train.drill = Core.drillUndo(); app.answered() } },
            onShare = {
                app.launch {
                    val pgn = Core.drillPgn()
                    sharePgn(app.activity, pgn.name, pgn.pgn)
                }
            },
            onIncludeAll = { on -> app.launch { train.drill = Core.drillIncludeAll(on) } },
            boardLine = app.board.line,
            onBoardLine = { app.board.tapLine() },
        )
        Screen.PUZZLES -> PuzzlesScreen(
            setup = train.puzzleSetup,
            loading = train.puzzleLoading,
            view = train.puzzle,
            onBack = { train.leavePuzzleSetup() },
            onStart = { theme, difficulty -> app.launch { train.startPuzzles(theme, difficulty, false) } },
            onEnd = { app.launch { train.endPuzzles() } },
            onMove = { uci -> app.launch { train.answerPuzzle(Core.puzzlesMove(uci)) } },
            onStep = { delta -> app.launch { train.puzzle = Core.puzzlesStep(delta) } },
            onShow = { which -> app.launch { train.puzzle = Core.puzzlesShow(which) } },
            onSkip = { app.launch { train.answerPuzzle(Core.puzzlesSkip()) } },
            onNext = { app.launch { train.answerPuzzle(Core.puzzlesNext()) } },
            boardLine = app.board.line,
            onBoardLine = { app.board.tapLine() },
            onShare = {
                app.launch {
                    val pgn = Core.puzzlesPgn()
                    sharePgn(app.activity, pgn.name, pgn.pgn)
                }
            },
        )
        Screen.DONE -> train.done?.let { finished ->
            SessionDoneScreen(
                done = finished,
                moreLabel = train.moreLabel.ifEmpty { null },
                onMore = { app.launch { train.morePuzzles() } },
                onBack = { app.back() },
            )
        }
        else -> Unit
    }
}
