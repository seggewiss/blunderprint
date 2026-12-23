package com.blunderprint.app

import org.json.JSONArray
import org.json.JSONObject

/** An error answer from the Python core: `error` is the kind, `text` the words to show. */
data class Problem(val error: String, val text: String)

/** Whether this phone is connected, and whether the backend removed it or it was stopped. */
data class AppState(val connected: Boolean, val removed: Boolean, val stopped: Boolean)

/** A join code read from a scanned QR code. */
data class JoinTarget(val address: String, val code: String, val problem: Problem?)

/** The answer to joining a library. */
data class JoinResult(val ok: Boolean, val complete: Boolean, val problem: Problem?)

/** The answer to one sync round. [newGames] is how many games the round brought in (0 when none or not sent). */
data class RoundResult(val state: String, val message: String, val newGames: Int = 0)

/** A device that shares the library. */
data class Device(val id: String, val name: String, val you: Boolean, val line: String)

/** What the Sync screen shows. */
data class SyncScreen(
    val badge: String, val style: String, val text: String, val button: String, // button "" = none
    val rows: List<Pair<String, String>>,   // in order: Backend, Today, New games
    val library: String,
    val devices: List<Device>,
    val problem: Problem?,
)

/** One task of today's plan. */
data class PlanTask(
    val id: Int, val title: String, val minutes: Int, val done: Boolean, val line: String = "", val action: TaskAction? = null,
)

/** What a task's button does: [kind] "play", "game" (open [gameId]) or "spot" (go through [gameId]). */
data class TaskAction(val kind: String, val label: String, val gameId: Int)

/** Picked for you: the exercise of the day, why, its length, and its button ("" when it's done). */
data class DayPick(
    val kind: String, val title: String, val line: String, val minutesText: String, val button: String, val gameId: Int,
    val done: Boolean,
)

/** Your best move of the week on Today: its card's [title], [text] and [line], and the game and move ([at]) it opens. */
data class BestMove(val title: String, val text: String, val line: String, val gameId: Int, val at: Int)

/** A card that says what went well: its title and text. */
data class Praise(val title: String, val text: String)

/** What the Today screen shows. [due] is how many drill cards are due, [bestMove] null when the week has none. */
data class Today(
    val date: String, val heroTitle: String, val heroLine: String, val due: Int, val gamesLine: String,
    val tasks: List<PlanTask>, val restDay: String, val weekLine: String, val weekMinutes: Int, val weekGoal: Int,
    val focusTitle: String, val focusText: String, val problem: Problem?, val bestMove: BestMove? = null,
    val pick: DayPick? = null,
)

/** Styled text from the core: [style, text] pairs. Styles are words: "b" bold, and one colour (good, warning, ...). */
typealias Spans = List<Pair<String, String>>

/** A board: its picture, whether black is at the bottom, the moves you may make (none when it isn't your turn). */
data class Board(
    val svg: String, val fen: String, val flip: Boolean, val legal: List<String>, val promotion: String,
)

/** Whose turn it is, and the last move ([last] is null at the start of a puzzle). */
data class Turn(val color: String, val text: String, val last: String?)

/** A locked card's or puzzle's verdict. [kind] is solved, sound, mistake, missed or skipped. */
data class Verdict(val kind: String, val title: String, val note: String, val grade: Spans)

/**
 * The move that is wanted, with its line. [at] is how many moves of [moves] are on the board, [showing] is
 * "move" or "yours", and [yours] is whether a "Your move" line exists.
 */
data class Solution(
    val title: String, val reason: String, val moves: List<String>, val at: Int, val yours: Boolean, val showing: String,
)

/** The kind of mistake: a pill, its detail, and the game move with its judgement. */
data class Category(val pill: String, val detail: String, val line: Spans)

/** One action of the "Wrong card?" sheet. */
data class Wrong(val id: String, val title: String, val text: String)

/** The words of an empty state. */
data class Empty(val title: String, val text: String)

/**
 * The Drill's answer. [next] is "puzzles" when Train 10 min goes on to the puzzles, with [summary] and [logged]
 * of the drill session.
 */
data class DrillView(
    val top: String,
    val session: Boolean,
    val state: String,
    val board: Board?,
    val turn: Turn?,
    val result: Verdict?,
    val solution: Solution?,
    val category: Category?,
    val nextLabel: String,
    val empty: Empty?,
    val includeAll: Boolean,
    val wrong: List<Wrong>,
    val thenContinue: Boolean,
    val delayMs: Long,
    val toast: String?,
    val undo: Boolean,
    val error: String?,
    val next: String,
    val summary: String,
    val logged: String,
)

/** The Puzzles' answer. [summary], [logged], [praise] and [noneSolved] are filled when the session is done. */
data class PuzzleView(
    val top: String,
    val state: String,
    val heading: String,
    val message: String,
    val board: Board?,
    val turn: Turn?,
    val result: Verdict?,
    val solution: Solution?,
    val category: Category?,
    val nextLabel: String,
    val moreLabel: String,
    val thenContinue: Boolean,
    val delayMs: Long,
    val toast: String?,
    val undo: Boolean,
    val error: String?,
    val summary: String,
    val logged: String,
    val praise: Praise? = null,
    val noneSolved: String = "",
)

/** Which buttons of an endgame are shown, and whether each is enabled (takeback, playon, hint, giveup). */
data class EndgameButtons(
    val takeback: Boolean,
    val takebackPrimary: Boolean,
    val playon: Boolean,
    val hint: Boolean,
    val giveup: Boolean,
    val again: String,
    val next: Boolean,
)

/** The Endgames' answer while a position is played. */
data class EndgameView(
    val top: String,
    val state: String,
    val board: Board?,
    val prompt: String,
    val lesson: Spans,
    val setup: String,
    val feedback: Spans,
    val buttons: EndgameButtons,
    val thenContinue: Boolean,
    val delayMs: Long,
    val toast: String?,
    val undo: Boolean,
    val error: String?,
)

/** The Train screen's lines. [waitingLine] is "" when no card waits for the PC. */
data class TrainMenu(
    val drillLine: String,
    val puzzlesLine: String,
    val endgamesLine: String,
    val waitingLine: String,
    val own: List<OwnPlace> = emptyList(),
)

/** One of Train's exercises on your own games: its [kind] ("playout", "hanging" or "spot"), its title and its line. */
data class OwnPlace(val kind: String, val title: String, val line: String)

/** A button of an exercise on your own games. */
data class OwnButton(val id: String, val label: String, val primary: Boolean, val enabled: Boolean)

/** A row of an exercise: a game or a move to tap (its [key], "" for none), and the line's colour word. */
data class OwnRow(val key: String, val title: String, val line: String, val style: String)

/** The steps through a game: the move on the board, and whether there is one before and after it. */
data class OwnNav(val label: String, val back: Boolean, val forward: Boolean)

/** The game an exercise opens: its id, and the move to open it on (-1 for the game's own choice). */
data class OwnGame(val id: Int, val ply: Int)

/**
 * An exercise on your own games as the core describes it. [tap] is a board to tap squares of, [follow] one the Pegasus
 * follows. [closed] says the screen is to be left, for [game] when it's set; [message] is then what was logged.
 */
data class OwnView(
    val title: String = "",
    val back: String = "",
    val top: String = "",
    val heading: String = "",
    val text: Spans = emptyList(),
    val board: Board? = null,
    val tap: Boolean = false,
    val follow: Boolean = false,
    val nav: OwnNav? = null,
    val rows: List<OwnRow> = emptyList(),
    val buttons: List<OwnButton> = emptyList(),
    val message: String = "",
    val thenContinue: Boolean = false,
    val delayMs: Long = 0,
    val closed: Boolean = false,
    val game: OwnGame? = null,
    val problem: String? = null,
)

/** The Puzzles setup: the account line, the themes and difficulties as (key, label) pairs, and the saved difficulty. */
data class PuzzlesSetup(
    val account: String,
    val themes: List<Pair<String, String>>,
    val difficulties: List<Pair<String, String>>,
    val difficulty: String,
    val difficultyNote: String,
    val prompt: String,
)

/** One endgame topic on the Endgames list. */
data class Topic(
    val id: String,
    val name: String,
    val line: String,
    val mastered: Boolean,
    val selected: Boolean,
    val intro: String,
    /** The method, one styled step each. */
    val method: List<Spans>,
    /** Show the method open (the topic wasn't tried today). */
    val showMethod: Boolean,
)

/** The Endgames list: its topics (each with its intro and method) and the session line. */
data class EndgamesMenu(
    val topics: List<Topic>,
    val sessionLine: String,
    val canDone: Boolean,
)

/**
 * The Session done screen: the heading, the summary and the logged line; [praise] is the card of your mistakes put right
 * (null for none) and [noneSolved] the words when nothing was solved ("" otherwise).
 */
data class SessionDone(
    val heading: String,
    val summary: String,
    val logged: String,
    val praise: Praise? = null,
    val noneSolved: String = "",
)

/** The kinds of mistake the Drill can change a card to, and the current one. */
data class Categories(val categories: List<String>, val current: String)

/** The PGN of a card or puzzle, and its name for the share sheet. */
data class Pgn(val pgn: String, val name: String)

/** One filter of the Games list: its id ("all", "count" or "other"), its label and whether it is the one shown. */
data class GameFilter(val id: String, val label: String, val selected: Boolean)

/**
 * One game row of the Games list. [result] is "Win", "Loss", "Draw" or "" and [resultStyle] its colour word; [good] is
 * the best thing in the game, "" when nothing stands out.
 */
data class GameRow(
    val id: Int,
    val opponent: String,
    val result: String,
    val resultStyle: String,
    val line2: String,
    val line3: String,
    val dimmed: Boolean,
    val good: String = "",
)

/** The Games list: its filters, search and count lines, the rows, and the empty state. */
data class GamesList(
    val title: String = "",
    val filters: List<GameFilter> = emptyList(),
    val query: String = "",
    val countLine: String = "",
    val waitingLine: String = "",
    val rows: List<GameRow> = emptyList(),
    val empty: Empty? = null,
    val problem: Problem? = null,
)

/** The answer to Sync games: its state ("ok", "offline", "unreachable", "not_connected" or "error") and its toast. */
data class GamesSync(val state: String, val toast: String)

/** One action of a game's actions sheet: its id ("open", "leave_out", "count_again", "white", "black", "share", "website") and label. */
data class GameAction(val id: String, val label: String)

/** The actions sheet of the game [id]: its title and its actions. */
data class GameActions(val id: Int = 0, val title: String = "", val actions: List<GameAction> = emptyList())

/** What an action of a game did: a toast, a website [url] and a [pgn] to share, each "" when not sent. */
data class GameActionResult(val toast: String, val url: String, val pgn: String)

/** A point of the evaluation graph's judgements: the ply and its style. */
data class GraphMark(val ply: Int, val style: String)

/** The evaluation graph: White's win % per ply (point k is ply k+1, from 0 to 100), and the judgement marks. */
data class Graph(val points: List<Float>, val marks: List<GraphMark>)

/** One move of the move list: its ply, SAN, judgement mark ("?!", "?", "??" or "") and style. */
data class GameMove(val ply: Int, val san: String, val mark: String, val style: String)

/** A row of the move list: the move number and the White and Black moves (null when missing). */
data class MoveRow(val no: Int, val white: GameMove?, val black: GameMove?)

/** One of your mistakes: its ply, move text, mark, style, category and the better move. */
data class GameMistake(
    val ply: Int,
    val move: String,
    val mark: String,
    val style: String,
    val category: String,
    val better: String,
)

/** One of your good moves: its ply, move text with its mark ("13...Nxg4!"), what it does and its kind (the pill). */
data class GoodMove(val ply: Int, val move: String, val line: String, val kind: String)

/** Something good about the whole game: its title ("You came back") and its line. */
data class GameFact(val title: String, val line: String)

/** One tab of a game: its id ("moves", "good", "mistakes" or "notes") and its label. */
data class GameTab(val id: String, val label: String)

/** One item of a game's overflow menu: its id ("share", "website", "analyse" or "flip") and label. */
data class GameMenuItem(val id: String, val label: String)

/**
 * One game, opened: its header and sub-line, the board, the current move's label and ply, the graph (null when the
 * game isn't analysed or the engine is hidden), the detail words, the move list, your mistakes, your notes, and the
 * overflow menu. [analysing] is true while the game is being analysed. [subGood] is the part of [sub] in green, [shown]
 * the ply of the move the label names (a mistake or good move is shown on the board before it), [tab] the tab the game
 * opens on, and [good], [facts] and [goodEmpty] fill the Good tab.
 */
data class GameView(
    val id: Int = 0,
    val title: String = "",
    val header: String = "",
    val sub: String = "",
    val analysed: Boolean = false,
    val board: Board? = null,
    val label: String = "",
    val ply: Int = 0,
    val lastPly: Int = 0,
    val graph: Graph? = null,
    val detail: Spans = emptyList(),
    val moves: List<MoveRow> = emptyList(),
    val mistakes: List<GameMistake> = emptyList(),
    val mistakesEmpty: String = "",
    val notes: String = "",
    val notesHint: String = "",
    val hideEngine: Boolean = false,
    val hiddenText: String = "",
    val menu: List<GameMenuItem> = emptyList(),
    val analysing: Boolean = false,
    val problem: Problem? = null,
    val subGood: String = "",
    val labelStyle: String = "",
    val shown: Int = 0,
    val tab: String = "moves",
    val tabs: List<GameTab> = emptyList(),
    val good: List<GoodMove> = emptyList(),
    val goodEmpty: String = "",
    val factsTitle: String = "",
    val facts: List<GameFact> = emptyList(),
)

/** One option of the category sheet: its id, its label and whether it is the current one. */
data class CategoryOption(val id: String, val label: String, val selected: Boolean)

/** The category sheet of a mistake: its title and the options. */
data class GameCategories(val title: String = "", val options: List<CategoryOption> = emptyList())

/** The action of a plan focus: its kind ("drill", "puzzles" or "" for none), its label and its argument. */
data class PlanAction(val kind: String, val label: String, val arg: String)

/** This week's focus: its title, its advice and the action button (null when there is none). */
data class PlanFocus(val title: String, val text: String, val action: PlanAction?)

/** One task of the week's plan: whether it can be ticked here and whether it is done. */
data class PlanTaskRow(
    val id: Int,
    val title: String,
    val line2: String,
    val minutesText: String,
    val tickable: Boolean,
    val done: Boolean,
)

/** One day of the week: its name, its date, whether it is today, its minutes and its tasks. */
data class PlanDay(
    val name: String,
    val date: String,
    val today: Boolean,
    val minutesText: String,
    val tasks: List<PlanTaskRow>,
)

/**
 * The Plan's answer: the title, the focus, the seven days and the footer. [toast] is set after a tick. [booksLine] is
 * "Next in your books: ..." under the week ("" when there are no books).
 */
data class PlanView(
    val title: String = "",
    val sub: String = "",
    val focus: PlanFocus? = null,
    val days: List<PlanDay> = emptyList(),
    val footer: String = "",
    val toast: String = "",
    val problem: Problem? = null,
    val booksLine: String = "",
    val milestones: Milestones? = null,
    val daily: DailyGame? = null,
)

/** The switch for a slow game every day: its title, its text and whether it's on. */
data class DailyGame(val title: String, val text: String, val on: Boolean)

/**
 * One milestone: its title, its line ("Done 14 Dec", "9 of 30 analysed" or ""), and whether you tick it here. One the
 * app counts has a [share] from 0 to 1 for its bar until it's done.
 */
data class Milestone(val id: Int, val title: String, val line: String, val done: Boolean, val tickable: Boolean, val share: Double?)

/** The milestones of your phase: their title, how many are done, and the rows. */
data class Milestones(val title: String, val text: String, val rows: List<Milestone>)

/** The Analysis switch on the Sync and devices screen: whether it is on, its title, its help and its status line. */
data class AnalysisSettings(val enabled: Boolean, val title: String, val help: String, val status: String)

/** The answer to one analysis run: how many games it analysed, skipped, and the cards it made. */
data class AnalysisRun(val analysed: Int, val skipped: Int, val cards: Int, val status: String)

/** Returns the problem when the answer is an error, else null. */
internal fun problemOf(o: JSONObject): Problem? =
    if (o.has("error")) Problem(o.optString("error"), o.optString("text")) else null

/**
 * The words to show for an error: the text of the core's error answer, or the error text of a view whose one action
 * failed. Null when the answer has no error.
 */
internal fun errorOf(o: JSONObject): String? = when {
    !o.has("error") -> null
    o.has("text") -> o.optString("text")
    else -> o.optString("error")
}

/** The objects of a JSON array, or none when the array is missing. */
private fun JSONArray?.objects(): List<JSONObject> =
    if (this == null) emptyList() else (0 until length()).map { getJSONObject(it) }

/** The strings of a JSON array, or none when the array is missing. */
private fun JSONArray?.strings(): List<String> =
    if (this == null) emptyList() else (0 until length()).map { optString(it) }

/** The [a, b] pairs of a JSON array (styled text, or key and label), or none when the array is missing. */
private fun JSONArray?.pairs(): List<Pair<String, String>> =
    if (this == null) emptyList() else (0 until length()).map { i ->
        val part = getJSONArray(i)
        part.optString(0) to part.optString(1)
    }

/** The value of [key] as text, or null when it is missing or JSON null. */
private fun JSONObject.optStringOrNull(key: String): String? =
    if (isNull(key)) null else optString(key).ifEmpty { null }

internal fun parseState(json: String): AppState {
    val o = JSONObject(json)
    if (problemOf(o) != null) return AppState(connected = false, removed = false, stopped = false)
    return AppState(
        connected = o.optBoolean("connected"),
        removed = o.optBoolean("removed"),
        stopped = o.optBoolean("stopped"),
    )
}

internal fun parseTarget(json: String): JoinTarget {
    val o = JSONObject(json)
    val problem = problemOf(o)
    if (problem != null) return JoinTarget(address = "", code = "", problem = problem)
    return JoinTarget(address = o.optString("address"), code = o.optString("code"), problem = null)
}

internal fun parseJoin(json: String): JoinResult {
    val o = JSONObject(json)
    val problem = problemOf(o)
    if (problem != null) return JoinResult(ok = false, complete = false, problem = problem)
    return JoinResult(ok = o.optBoolean("ok"), complete = o.optBoolean("complete"), problem = null)
}

internal fun parseRound(json: String): RoundResult {
    val o = JSONObject(json)
    if (problemOf(o) != null) return RoundResult(state = "", message = "")
    return RoundResult(state = o.optString("state"), message = o.optString("message"), newGames = o.optInt("new_games"))
}

internal fun parseScreen(json: String): SyncScreen {
    val o = JSONObject(json)
    val problem = problemOf(o)
    if (problem != null) {
        return SyncScreen(
            badge = "", style = "", text = "", button = "", rows = emptyList(),
            library = "", devices = emptyList(), problem = problem,
        )
    }
    // [label, text] pairs, in the core's order (Backend, Today, New games): a JSON object's keys have no order.
    val pairs = o.optJSONArray("rows")
    val rows = if (pairs == null) emptyList() else (0 until pairs.length()).map { i ->
        val pair = pairs.getJSONArray(i)
        pair.optString(0) to pair.optString(1)
    }
    val devices = o.optJSONArray("devices").objects().map { d ->
        Device(id = d.optString("id"), name = d.optString("name"), you = d.optBoolean("you"), line = d.optString("line"))
    }
    return SyncScreen(
        badge = o.optString("badge"),
        style = o.optString("style"),
        text = o.optString("text"),
        button = o.optString("button"),
        rows = rows,
        library = o.optString("library"),
        devices = devices,
        problem = null,
    )
}

internal fun parseToday(json: String): Today {
    val o = JSONObject(json)
    val problem = problemOf(o)
    if (problem != null) {
        return Today(
            date = "", heroTitle = "", heroLine = "", due = 0, gamesLine = "", tasks = emptyList(), restDay = "",
            weekLine = "", weekMinutes = 0, weekGoal = 0, focusTitle = "", focusText = "", problem = problem,
        )
    }
    val tasks = o.optJSONArray("tasks").objects().map { t ->
        PlanTask(
            id = t.optInt("id"),
            title = t.optString("title"),
            minutes = t.optInt("minutes"),
            done = t.optBoolean("done"),
            line = t.optString("line"),
            action = t.optJSONObject("action")?.let { a ->
                TaskAction(kind = a.optString("kind"), label = a.optString("label"), gameId = a.optInt("game_id"))
            },
        )
    }
    return Today(
        date = o.optString("date"),
        heroTitle = o.optString("hero_title"),
        heroLine = o.optString("hero_line"),
        due = o.optInt("due"),
        gamesLine = o.optString("games_line"),
        tasks = tasks,
        restDay = o.optString("rest_day"),
        weekLine = o.optString("week_line"),
        weekMinutes = o.optInt("week_minutes"),
        weekGoal = o.optInt("week_goal"),
        focusTitle = o.optString("focus_title"),
        focusText = o.optString("focus_text"),
        problem = null,
        bestMove = o.optJSONObject("best_move")?.let { m ->
            BestMove(
                title = m.optString("title"),
                text = m.optString("text"),
                line = m.optString("line"),
                gameId = m.optInt("game_id"),
                at = m.optInt("at"),
            )
        },
        pick = o.optJSONObject("pick")?.let { p ->
            DayPick(
                kind = p.optString("kind"),
                title = p.optString("title"),
                line = p.optString("line"),
                minutesText = p.optString("minutes_text"),
                button = p.optString("button"),
                gameId = p.optInt("game_id"),
                done = p.optBoolean("done"),
            )
        },
    )
}

private fun JSONObject.board(): Board? = optJSONObject("board")?.let { b ->
    Board(
        svg = b.optString("svg"),
        fen = b.optString("fen"),
        flip = b.optBoolean("flip"),
        legal = b.optJSONArray("legal").strings(),
        promotion = b.optString("promotion", "queen"),
    )
}

private fun JSONObject.turn(): Turn? = optJSONObject("turn")?.let { t ->
    Turn(color = t.optString("color"), text = t.optString("text"), last = t.optStringOrNull("last"))
}

private fun JSONObject.verdict(): Verdict? = optJSONObject("result")?.let { r ->
    Verdict(
        kind = r.optString("kind"),
        title = r.optString("title"),
        note = r.optString("note"),
        grade = r.optJSONArray("grade").pairs(),
    )
}

private fun JSONObject.solution(): Solution? = optJSONObject("solution")?.let { s ->
    Solution(
        title = s.optString("title"),
        reason = s.optString("reason"),
        moves = s.optJSONArray("moves").strings(),
        at = s.optInt("at"),
        yours = s.optBoolean("yours"),
        showing = s.optString("showing"),
    )
}

private fun JSONObject.category(): Category? = optJSONObject("category")?.let { c ->
    Category(pill = c.optString("pill"), detail = c.optString("detail"), line = c.optJSONArray("line").pairs())
}

private fun JSONObject.empty(): Empty? = optJSONObject("empty")?.let { e ->
    Empty(title = e.optString("title"), text = e.optString("text"))
}

private fun JSONObject.wrongs(): List<Wrong> = optJSONArray("wrong").objects().map { w ->
    Wrong(id = w.optString("id"), title = w.optString("title"), text = w.optString("text"))
}

/** A drill answer: a card, a locked card, an empty state, or the next step of Train 10 min. */
internal fun parseDrill(json: String): DrillView {
    val o = JSONObject(json)
    return DrillView(
        top = o.optString("top"),
        session = o.optBoolean("session"),
        state = o.optString("state"),
        board = o.board(),
        turn = o.turn(),
        result = o.verdict(),
        solution = o.solution(),
        category = o.category(),
        nextLabel = o.optString("next_label"),
        empty = o.empty(),
        includeAll = o.optBoolean("include_all"),
        wrong = o.wrongs(),
        thenContinue = o.optString("then") == "continue",
        delayMs = o.optLong("delay_ms"),
        toast = o.optStringOrNull("toast"),
        undo = o.optBoolean("undo"),
        error = errorOf(o),
        next = o.optString("next"),
        summary = o.optString("summary"),
        logged = o.optString("logged"),
    )
}

/** A puzzle answer: a setup, a play position, a locked puzzle, or the done session. */
internal fun parsePuzzle(json: String): PuzzleView {
    val o = JSONObject(json)
    return PuzzleView(
        top = o.optString("top"),
        state = o.optString("state"),
        heading = o.optString("heading"),
        message = o.optString("message"),
        board = o.board(),
        turn = o.turn(),
        result = o.verdict(),
        solution = o.solution(),
        category = o.category(),
        nextLabel = o.optString("next_label"),
        moreLabel = o.optString("more_label"),
        thenContinue = o.optString("then") == "continue",
        delayMs = o.optLong("delay_ms"),
        toast = o.optStringOrNull("toast"),
        undo = o.optBoolean("undo"),
        error = errorOf(o),
        summary = o.optString("summary"),
        logged = o.optString("logged"),
        praise = o.praise(),
        noneSolved = o.optString("none_solved"),
    )
}

/** The Puzzles setup: the themes and difficulties to choose from. */
internal fun parsePuzzlesSetup(json: String): PuzzlesSetup {
    val o = JSONObject(json)
    return PuzzlesSetup(
        account = o.optString("account"),
        themes = o.optJSONArray("themes").pairs(),
        difficulties = o.optJSONArray("difficulties").pairs(),
        difficulty = o.optString("difficulty"),
        difficultyNote = o.optString("difficulty_note"),
        prompt = o.optString("prompt"),
    )
}

/** The Train screen's lines. */
internal fun parseTrainMenu(json: String): TrainMenu {
    val o = JSONObject(json)
    return TrainMenu(
        drillLine = o.optString("drill_line"),
        puzzlesLine = o.optString("puzzles_line"),
        endgamesLine = o.optString("endgames_line"),
        waitingLine = o.optString("waiting_line"),
        own = o.optJSONArray("own").objects().map { p ->
            OwnPlace(kind = p.optString("kind"), title = p.optString("title"), line = p.optString("line"))
        },
    )
}

/** An answer of an exercise on your own games. An error answer gives its problem. */
internal fun parseOwn(json: String): OwnView {
    val o = JSONObject(json)
    return OwnView(
        title = o.optString("title"),
        back = o.optString("back"),
        top = o.optString("top"),
        heading = o.optString("heading"),
        text = o.optJSONArray("text").pairs(),
        board = o.board(),
        tap = o.optBoolean("tap"),
        follow = o.optBoolean("follow"),
        nav = o.optJSONObject("nav")?.let { n ->
            OwnNav(label = n.optString("label"), back = n.optBoolean("back"), forward = n.optBoolean("forward"))
        },
        rows = o.optJSONArray("rows").objects().map { r ->
            OwnRow(key = r.optString("key"), title = r.optString("title"), line = r.optString("line"), style = r.optString("style"))
        },
        buttons = o.optJSONArray("buttons").objects().map { b ->
            OwnButton(
                id = b.optString("id"),
                label = b.optString("label"),
                primary = b.optBoolean("primary"),
                enabled = b.optBoolean("enabled", true),
            )
        },
        message = o.optString("message"),
        thenContinue = o.optString("then") == "continue",
        delayMs = o.optLong("delay_ms"),
        closed = o.optBoolean("closed"),
        game = o.optJSONObject("game")?.let { g -> OwnGame(id = g.optInt("id"), ply = g.optInt("ply", -1)) },
        problem = problemOf(o)?.text,
    )
}

/** An endgame answer: a position being played, with its buttons. */
internal fun parseEndgame(json: String): EndgameView {
    val o = JSONObject(json)
    val b = o.optJSONObject("buttons") ?: JSONObject()
    return EndgameView(
        top = o.optString("top"),
        state = o.optString("state"),
        board = o.board(),
        prompt = o.optString("prompt"),
        lesson = o.optJSONArray("lesson").pairs(),
        setup = o.optString("setup"),
        feedback = o.optJSONArray("feedback").pairs(),
        buttons = EndgameButtons(
            takeback = b.optBoolean("takeback"),
            takebackPrimary = b.optBoolean("takeback_primary"),
            playon = b.optBoolean("playon"),
            hint = b.optBoolean("hint"),
            giveup = b.optBoolean("giveup"),
            again = b.optString("again"),
            next = b.optBoolean("next"),
        ),
        thenContinue = o.optString("then") == "continue",
        delayMs = o.optLong("delay_ms"),
        toast = o.optStringOrNull("toast"),
        undo = o.optBoolean("undo"),
        error = errorOf(o),
    )
}

/** The Endgames list. */
internal fun parseEndgamesMenu(json: String): EndgamesMenu {
    val o = JSONObject(json)
    val topics = o.optJSONArray("topics").objects().map { t ->
        Topic(
            id = t.optString("id"),
            name = t.optString("name"),
            line = t.optString("line"),
            mastered = t.optBoolean("mastered"),
            selected = t.optBoolean("selected"),
            intro = t.optString("intro"),
            method = t.optJSONArray("method").let { steps ->
                if (steps == null) emptyList() else (0 until steps.length()).map { steps.optJSONArray(it).pairs() }
            },
            showMethod = t.optBoolean("show_method"),
        )
    }
    return EndgamesMenu(
        topics = topics,
        sessionLine = o.optString("session_line"),
        canDone = o.optBoolean("can_done"),
    )
}

/** The Session done screen's words. The summary is "summary", or "message" when the core sends it as that. */
internal fun parseDone(json: String): SessionDone {
    val o = JSONObject(json)
    return SessionDone(
        heading = o.optString("heading"),
        summary = o.optString("summary").ifEmpty { o.optString("message") },
        logged = o.optString("logged"),
        praise = o.praise(),
        noneSolved = o.optString("none_solved"),
    )
}

/** The drill, left: the words of its log as [SessionDone.logged] (or of an error), and what a session put right. */
internal fun parseDrillLeave(json: String): SessionDone {
    val o = JSONObject(json)
    return SessionDone(
        heading = "",
        summary = "",
        logged = parseMessage(json),
        praise = o.praise(),
        noneSolved = o.optString("none_solved"),
    )
}

private fun JSONObject.praise(): Praise? = optJSONObject("praise")?.let { p ->
    Praise(title = p.optString("title"), text = p.optString("text"))
}

/** The words of an answer that has a "message" (such as the endgames' Done for today), or of its error. */
internal fun parseMessage(json: String): String {
    val o = JSONObject(json)
    return o.optString("message").ifEmpty { errorOf(o) ?: "" }
}

/** The categories a card can change to. */
internal fun parseCategories(json: String): Categories {
    val o = JSONObject(json)
    return Categories(categories = o.optJSONArray("categories").strings(), current = o.optString("current"))
}

/** A PGN and its name. */
internal fun parsePgn(json: String): Pgn {
    val o = JSONObject(json)
    return Pgn(pgn = o.optString("pgn"), name = o.optString("name"))
}

/** The Games list. An error answer gives its problem and no rows. */
internal fun parseGamesList(json: String): GamesList {
    val o = JSONObject(json)
    val problem = problemOf(o)
    if (problem != null) return GamesList(problem = problem)
    return GamesList(
        title = o.optString("title"),
        filters = o.optJSONArray("filters").objects().map { f ->
            GameFilter(id = f.optString("id"), label = f.optString("label"), selected = f.optBoolean("selected"))
        },
        query = o.optString("query"),
        countLine = o.optString("count_line"),
        waitingLine = o.optString("waiting_line"),
        rows = o.optJSONArray("rows").objects().map { r ->
            GameRow(
                id = r.optInt("id"),
                opponent = r.optString("opponent"),
                result = r.optString("result"),
                resultStyle = r.optString("result_style"),
                line2 = r.optString("line2"),
                line3 = r.optString("line3"),
                dimmed = r.optBoolean("dimmed"),
                good = r.optString("good"),
            )
        },
        empty = o.optJSONObject("empty")?.let { e -> Empty(title = e.optString("heading"), text = e.optString("text")) },
    )
}

/** The answer to Sync games. An error answer gives its text as the toast. */
internal fun parseGamesSync(json: String): GamesSync {
    val o = JSONObject(json)
    val problem = problemOf(o)
    if (problem != null) return GamesSync(state = "error", toast = problem.text)
    return GamesSync(state = o.optString("state"), toast = o.optString("toast"))
}

/** The actions sheet of the game [id]. The answer has no id, so the caller gives it. */
internal fun parseGameActions(json: String, id: Int): GameActions {
    val o = JSONObject(json)
    if (problemOf(o) != null) return GameActions(id = id)
    return GameActions(
        id = id,
        title = o.optString("title"),
        actions = o.optJSONArray("actions").objects().map { a ->
            GameAction(id = a.optString("id"), label = a.optString("label"))
        },
    )
}

/** What a game action did: its toast, and the website or PGN it gives. */
internal fun parseGameActionResult(json: String): GameActionResult {
    val o = JSONObject(json)
    val problem = problemOf(o)
    if (problem != null) return GameActionResult(toast = problem.text, url = "", pgn = "")
    return GameActionResult(toast = o.optString("toast"), url = o.optString("url"), pgn = o.optString("pgn"))
}

/** One move of the move list, or null when the key is missing or null. */
private fun JSONObject.gameMove(key: String): GameMove? = optJSONObject(key)?.let { m ->
    GameMove(ply = m.optInt("ply"), san = m.optString("san"), mark = m.optString("mark"), style = m.optString("style"))
}

/** The numbers of a JSON array, or none when the array is missing. */
private fun JSONArray?.floats(): List<Float> =
    if (this == null) emptyList() else (0 until length()).map { optDouble(it).toFloat() }

/** An opened game. An error answer gives its problem and an empty game. */
internal fun parseGameView(json: String): GameView {
    val o = JSONObject(json)
    val problem = problemOf(o)
    if (problem != null) return GameView(problem = problem)
    val graph = o.optJSONObject("graph")?.let { g ->
        Graph(
            points = g.optJSONArray("points").floats(),
            marks = g.optJSONArray("marks").objects().map { m ->
                GraphMark(ply = m.optInt("ply"), style = m.optString("style"))
            },
        )
    }
    return GameView(
        id = o.optInt("id"),
        title = o.optString("title"),
        header = o.optString("header"),
        sub = o.optString("sub"),
        analysed = o.optBoolean("analysed"),
        board = o.board(),
        label = o.optString("label"),
        ply = o.optInt("ply"),
        lastPly = o.optInt("last_ply"),
        graph = graph,
        detail = o.optJSONArray("detail").pairs(),
        moves = o.optJSONArray("moves").objects().map { m ->
            MoveRow(no = m.optInt("no"), white = m.gameMove("white"), black = m.gameMove("black"))
        },
        mistakes = o.optJSONArray("mistakes").objects().map { m ->
            GameMistake(
                ply = m.optInt("ply"),
                move = m.optString("move"),
                mark = m.optString("mark"),
                style = m.optString("style"),
                category = m.optString("category"),
                better = m.optString("better"),
            )
        },
        mistakesEmpty = o.optString("mistakes_empty"),
        notes = o.optString("notes"),
        notesHint = o.optString("notes_hint"),
        hideEngine = o.optBoolean("hide_engine"),
        hiddenText = o.optString("hidden_text"),
        menu = o.optJSONArray("menu").objects().map { m ->
            GameMenuItem(id = m.optString("id"), label = m.optString("label"))
        },
        analysing = o.optBoolean("analysing"),
        subGood = o.optString("sub_good"),
        labelStyle = o.optString("label_style"),
        shown = o.optInt("shown", o.optInt("ply")),
        tab = o.optString("tab", "moves"),
        tabs = o.optJSONArray("tabs").objects().map { t -> GameTab(id = t.optString("id"), label = t.optString("label")) },
        good = o.optJSONArray("good").objects().map { m ->
            GoodMove(ply = m.optInt("ply"), move = m.optString("move"), line = m.optString("line"), kind = m.optString("kind"))
        },
        goodEmpty = o.optString("good_empty"),
        factsTitle = o.optString("facts_title"),
        facts = o.optJSONArray("facts").objects().map { f -> GameFact(title = f.optString("title"), line = f.optString("line")) },
    )
}

/** The category sheet of a mistake. */
internal fun parseGameCategories(json: String): GameCategories {
    val o = JSONObject(json)
    if (problemOf(o) != null) return GameCategories()
    return GameCategories(
        title = o.optString("title"),
        options = o.optJSONArray("options").objects().map { c ->
            CategoryOption(id = c.optString("id"), label = c.optString("label"), selected = c.optBoolean("selected"))
        },
    )
}

/** The words of Save notes: the "saved" word of the core. */
internal fun parseSaved(json: String): String = JSONObject(json).optString("saved")

/** The Plan's answer. An error answer gives its problem and no days. */
internal fun parsePlan(json: String): PlanView {
    val o = JSONObject(json)
    val problem = problemOf(o)
    if (problem != null) return PlanView(problem = problem)
    val focus = o.optJSONObject("focus")?.let { f ->
        PlanFocus(
            title = f.optString("title"),
            text = f.optString("text"),
            action = f.optJSONObject("action")?.let { a ->
                PlanAction(kind = a.optString("kind"), label = a.optString("label"), arg = a.optString("arg"))
            },
        )
    }
    return PlanView(
        title = o.optString("title"),
        sub = o.optString("sub"),
        focus = focus,
        days = o.optJSONArray("days").objects().map { d ->
            PlanDay(
                name = d.optString("name"),
                date = d.optString("date"),
                today = d.optBoolean("today"),
                minutesText = d.optString("minutes_text"),
                tasks = d.optJSONArray("tasks").objects().map { t ->
                    PlanTaskRow(
                        id = t.optInt("id"),
                        title = t.optString("title"),
                        line2 = t.optString("line2"),
                        minutesText = t.optString("minutes_text"),
                        tickable = t.optBoolean("tickable"),
                        done = t.optBoolean("done"),
                    )
                },
            )
        },
        footer = o.optString("footer"),
        toast = o.optString("toast"),
        booksLine = o.optString("books_line"),
        daily = o.optJSONObject("daily")?.let { d ->
            DailyGame(title = d.optString("title"), text = d.optString("text"), on = d.optBoolean("on"))
        },
        milestones = o.optJSONObject("milestones")?.let { m ->
            Milestones(
                title = m.optString("title"),
                text = m.optString("text"),
                rows = m.optJSONArray("rows").objects().map { r ->
                    Milestone(
                        id = r.optInt("id"),
                        title = r.optString("title"),
                        line = r.optString("line"),
                        done = r.optBoolean("done"),
                        tickable = r.optBoolean("tickable"),
                        share = if (r.isNull("share")) null else r.optDouble("share"),
                    )
                },
            )
        },
    )
}

/** The Analysis switch's words and whether it is on. */
internal fun parseAnalysisSettings(json: String): AnalysisSettings {
    val o = JSONObject(json)
    return AnalysisSettings(
        enabled = o.optBoolean("enabled"),
        title = o.optString("title"),
        help = o.optString("help"),
        status = o.optString("status"),
    )
}

/** The answer to one analysis run. */
internal fun parseAnalysisRun(json: String): AnalysisRun {
    val o = JSONObject(json)
    return AnalysisRun(
        analysed = o.optInt("analysed"),
        skipped = o.optInt("skipped"),
        cards = o.optInt("cards"),
        status = o.optString("status"),
    )
}

/** One choice of a list of buttons, chips or the piece palette: its id and its label. */
data class Choice(val id: String, val label: String)

/** A card's words: its title and its text. */
data class Notice(val title: String, val text: String)

/** A card's words with its button: its title, its text and the button's label. */
data class Prompt(val title: String, val text: String, val button: String)

/** One book of the Books list: its id, its name, and its two lines (the pages, then the counts or "not started"). */
data class BookRow(val uid: String, val name: String, val line1: String, val line2: String)

/** The Books screen: its title, the scan button's label, the empty state or the redo card, and the books. */
data class BooksView(
    val title: String = "",
    val scan: String = "",
    val empty: Prompt? = null,
    val redo: Prompt? = null,
    val books: List<BookRow> = emptyList(),
    val problem: Problem? = null,
)

/** One page of an open book: its id, its title ("Page 14") and its counts line. */
data class BookPage(val uid: String, val title: String, val line: String)

/** The words of a book's delete dialog. */
data class DeleteWords(val title: String, val text: String, val confirm: String, val cancel: String)

/** An open book: its pages, its overflow menu and the words of its delete dialog. */
data class BookView(
    val uid: String = "",
    val name: String = "",
    val pages: List<BookPage> = emptyList(),
    val menu: List<Choice> = emptyList(),
    val delete: DeleteWords? = null,
    val problem: Problem? = null,
)

/** A book a scanned page can go to. */
data class ScanBook(val uid: String, val name: String)

/** One diagram of a read page: its number, its small board, its status ("read", "check", "impossible" or "out") and its turn. */
data class ScanDiagram(val n: Int, val board: Board?, val status: String, val turn: String)

/** A kind of task a page can ask: its id, its title and its explanation. */
data class TaskChoice(val id: String, val title: String, val text: String)

/** The error of a read page: its words and its buttons ("retake", "cancel" or "check"). */
data class ScanError(val title: String, val text: String, val buttons: List<Choice>)

/**
 * A read page. [state] is "read", "none" or "blurry"; [primary] is the button that goes on ("check" or "save"). [problem]
 * is what stops the page from being saved ("" when nothing does). [failure] is an error answer of the core.
 */
data class ScanView(
    val state: String = "",
    val title: String = "",
    val text: String = "",
    val diagrams: List<ScanDiagram> = emptyList(),
    val turnLine: String = "",
    val books: List<ScanBook> = emptyList(),
    val bookUid: String = "",
    val newBook: String = "",
    val page: Int? = null,
    val task: String = "",
    val tasks: List<TaskChoice> = emptyList(),
    val taskText: String = "",
    val error: ScanError? = null,
    val primary: Choice? = null,
    val retake: String = "",
    val problem: String = "",
    val failure: Problem? = null,
)

/**
 * One diagram to check: its number, title and sub-line, its board (the marked square highlighted), the square, the
 * words about it, the palette, the turn and its choices, the problem (null when none), the leave button's label and
 * the next step. [failure] is an error answer of the core.
 */
data class FixView(
    val n: Int = 0,
    val title: String = "",
    val sub: String = "",
    val board: Board? = null,
    val square: String = "",
    val text: String = "",
    val ask: String = "",
    val pieces: List<Choice> = emptyList(),
    val turn: String = "",
    val turns: List<Choice> = emptyList(),
    val problem: Notice? = null,
    val leave: String = "",
    val next: Choice? = null,
    val failure: Problem? = null,
)

/** The Replace dialog of a page that is already in its book: its words. */
data class Exists(val title: String, val text: String, val replace: String, val cancel: String)

/**
 * The answer to saving a page. [saved] is the saved card, with [title], [text], [pageUid] and [buttons]; [exists] is the
 * Replace dialog when the page is already there. [problem] is what stops the save ("" when nothing does).
 */
data class SaveResult(
    val saved: Boolean,
    val exists: Exists?,
    val title: String,
    val text: String,
    val pageUid: String,
    val buttons: List<Choice>,
    val problem: String,
)

/** The verdict of an exercise: its kind, title, its styled [spans] and the book's line ([book]) and grade. */
data class ExerciseResult(
    val kind: String,
    val title: String,
    val spans: Spans,
    val book: String,
    val grade: Spans,
)

/** The mark card of an exercise from another task: its title, the book's task, its text and the Right and Wrong labels. */
data class ExerciseMark(val title: String, val task: String, val text: String, val right: String, val wrong: String)

/** The line of an exercise: its move labels and how many of them are on the board ([pos]). */
data class ExerciseLine(val labels: List<String>, val pos: Int)

/** The page-done card: its words, the next page's number (null when none) and its buttons ("scan" or "books"). */
data class ExerciseDone(val title: String, val text: String, val nextPage: Int?, val buttons: List<Choice>)

/**
 * One exercise, or a position of a page. [kind] is "find", "other" or "positions". [failure] is an error answer of the
 * core.
 */
data class ExerciseView(
    val title: String = "",
    val sub: String = "",
    val board: Board? = null,
    val prompt: String = "",
    val hint: String = "",
    val answered: Boolean = false,
    val kind: String = "",
    val result: ExerciseResult? = null,
    val mark: ExerciseMark? = null,
    val line: ExerciseLine? = null,
    val buttons: List<Choice> = emptyList(),
    val done: ExerciseDone? = null,
    /** The exercise's own id, sent to the core when the exercise is set up on the Pegasus. */
    val uid: String = "",
    val pageUid: String = "",
    val bookUid: String = "",
    val failure: Problem? = null,
)

/** One choice of an object list: [id] and [label] of each object of the array [key]. */
private fun JSONObject.choices(key: String): List<Choice> =
    optJSONArray(key).objects().map { c -> Choice(id = c.optString("id"), label = c.optString("label")) }

/** The title and text of the object at [key], or null when it is missing. */
private fun JSONObject.notice(key: String): Notice? =
    optJSONObject(key)?.let { n -> Notice(title = n.optString("title"), text = n.optString("text")) }

/** The title, text and button of this object. */
private fun JSONObject.prompt(): Prompt = Prompt(title = optString("title"), text = optString("text"), button = optString("button"))

/** The int of [key], or null when the key is missing or JSON null. */
private fun JSONObject.optIntOrNull(key: String): Int? = if (isNull(key)) null else optInt(key)

/** Styled text that the core may send as a list of [style, text] pairs, or as one plain string. */
private fun JSONObject.spansOrText(key: String): Spans = when (val value = opt(key)) {
    is JSONArray -> value.pairs()
    is String -> if (value.isEmpty()) emptyList() else listOf("" to value)
    else -> emptyList()
}

/** The Books screen. An error answer gives its problem and no books. */
internal fun parseBooks(json: String): BooksView {
    val o = JSONObject(json)
    val problem = problemOf(o)
    if (problem != null) return BooksView(problem = problem)
    return BooksView(
        title = o.optString("title"),
        scan = o.optString("scan"),
        empty = o.optJSONObject("empty")?.prompt(),
        redo = o.optJSONObject("redo")?.prompt(),
        books = o.optJSONArray("books").objects().map { b ->
            BookRow(uid = b.optString("uid"), name = b.optString("name"), line1 = b.optString("line1"), line2 = b.optString("line2"))
        },
    )
}

/** An open book. An error answer gives its problem and no pages. */
internal fun parseBook(json: String): BookView {
    val o = JSONObject(json)
    val problem = problemOf(o)
    if (problem != null) return BookView(problem = problem)
    return BookView(
        uid = o.optString("uid"),
        name = o.optString("name"),
        pages = o.optJSONArray("pages").objects().map { p ->
            BookPage(uid = p.optString("uid"), title = p.optString("title"), line = p.optString("line"))
        },
        menu = o.choices("menu"),
        delete = o.optJSONObject("delete")?.let { d ->
            DeleteWords(title = d.optString("title"), text = d.optString("text"), confirm = d.optString("confirm"), cancel = d.optString("cancel"))
        },
    )
}

/** Whether the photo was read (the answer of scan_read). */
internal fun parseScanRead(json: String): Boolean = JSONObject(json).optBoolean("ok")

/** A read page. An error answer gives its failure and an empty page. */
internal fun parseScanView(json: String): ScanView {
    val o = JSONObject(json)
    // The scan view's own "error" is an object (the blurry or no-diagram box); only a string one is a failed call.
    if (o.opt("error") is String) return ScanView(failure = problemOf(o))
    return ScanView(
        state = o.optString("state"),
        title = o.optString("title"),
        text = o.optString("text"),
        diagrams = o.optJSONArray("diagrams").objects().map { d ->
            ScanDiagram(n = d.optInt("n"), board = d.board(), status = d.optString("status"), turn = d.optString("turn"))
        },
        turnLine = o.optString("turn_line"),
        books = o.optJSONArray("books").objects().map { b -> ScanBook(uid = b.optString("uid"), name = b.optString("name")) },
        bookUid = o.optString("book_uid"),
        newBook = o.optString("new_book"),
        page = o.optIntOrNull("page"),
        task = o.optString("task"),
        tasks = o.optJSONArray("tasks").objects().map { t ->
            TaskChoice(id = t.optString("id"), title = t.optString("title"), text = t.optString("text"))
        },
        taskText = o.optString("task_text"),
        error = o.optJSONObject("error")?.let { e -> ScanError(title = e.optString("title"), text = e.optString("text"), buttons = e.choices("buttons")) },
        primary = o.optJSONObject("primary")?.let { p -> Choice(id = p.optString("id"), label = p.optString("label")) },
        retake = o.optString("retake"),
        problem = o.optString("problem"),
    )
}

/** A diagram to check. An error answer gives its failure and an empty view. */
internal fun parseFix(json: String): FixView {
    val o = JSONObject(json)
    val problem = problemOf(o)
    if (problem != null) return FixView(failure = problem)
    return FixView(
        n = o.optInt("n"),
        title = o.optString("title"),
        sub = o.optString("sub"),
        board = o.board(),
        square = o.optString("square"),
        text = o.optString("text"),
        ask = o.optString("ask"),
        pieces = o.choices("pieces"),
        turn = o.optString("turn"),
        turns = o.choices("turns"),
        problem = o.notice("problem"),
        leave = o.optString("leave"),
        next = o.optJSONObject("next")?.let { n -> Choice(id = n.optString("id"), label = n.optString("label")) },
    )
}

/** The answer to saving a page. An error answer gives its text as the problem. */
internal fun parseSave(json: String): SaveResult {
    val o = JSONObject(json)
    val problem = problemOf(o)
    if (problem != null) {
        return SaveResult(saved = false, exists = null, title = "", text = "", pageUid = "", buttons = emptyList(), problem = problem.text)
    }
    return SaveResult(
        saved = o.optBoolean("saved"),
        exists = o.optJSONObject("exists")?.let { e ->
            Exists(title = e.optString("title"), text = e.optString("text"), replace = e.optString("replace"), cancel = e.optString("cancel"))
        },
        title = o.optString("title"),
        text = o.optString("text"),
        pageUid = o.optString("page_uid"),
        buttons = o.choices("buttons"),
        problem = o.optString("problem"),
    )
}

/** An exercise or a position. An error answer gives its failure and an empty view. */
internal fun parseExercise(json: String): ExerciseView {
    val o = JSONObject(json)
    // A failed call has no view; a view whose one action failed (a move that isn't legal) keeps it, with the words.
    if (o.has("error") && !o.has("board")) return ExerciseView(failure = problemOf(o))
    val actionError = o.optString("error").takeIf { o.has("error") && it.isNotEmpty() }
    return ExerciseView(
        failure = actionError?.let { Problem("error", it) },
        title = o.optString("title"),
        sub = o.optString("sub"),
        board = o.board(),
        prompt = o.optString("prompt"),
        hint = o.optString("hint"),
        answered = o.optBoolean("answered"),
        kind = o.optString("kind"),
        result = o.optJSONObject("result")?.let { r ->
            ExerciseResult(
                kind = r.optString("kind"),
                title = r.optString("title"),
                spans = r.spansOrText("spans"),
                book = r.optString("book"),
                grade = r.spansOrText("grade"),
            )
        },
        mark = o.optJSONObject("mark")?.let { m ->
            ExerciseMark(title = m.optString("title"), task = m.optString("task"), text = m.optString("text"), right = m.optString("right"), wrong = m.optString("wrong"))
        },
        line = o.optJSONObject("line")?.let { l -> ExerciseLine(labels = l.optJSONArray("labels").strings(), pos = l.optInt("pos")) },
        buttons = o.choices("buttons"),
        done = o.optJSONObject("done")?.let { d ->
            ExerciseDone(title = d.optString("title"), text = d.optString("text"), nextPage = d.optIntOrNull("next_page"), buttons = d.choices("buttons"))
        },
        uid = o.optString("uid"),
        pageUid = o.optString("page_uid"),
        bookUid = o.optString("book_uid"),
    )
}

/** The Pegasus's status line: its words, whether it is connected, and whether a board was remembered. */
data class EboardStatus(val line: String, val connected: Boolean, val known: Boolean)

/** One button of a settings card: its id and its label. */
data class CardButton(val id: String, val label: String)

/** The Electronic board card of Settings: its words, its state, the address it knows and its buttons. */
data class EboardSettings(
    val title: String,
    val description: String,
    val status: String,
    val connected: Boolean,
    val known: Boolean,
    val address: String,
    val buttons: List<CardButton>,
    val reconnectLine: String,
)

/** The Bluetooth session with the Pegasus: service and characteristic ids, the commands in hex, and the timings in ms. */
data class EboardSession(
    val service: String,
    val rx: String,
    val tx: String,
    val cccd: String,
    val key: String,
    val afterKeyMs: Long,
    val start: List<String>,
    val dump: String,
    val dumpTries: Int,
    val dumpEveryMs: Long,
    val battery: String,
    val batteryEveryS: Long,
    val ledsOff: String,
    val settleMs: Long,
)

/** What the core made of one notification: whether the position came, whether a move may be complete, and lights. */
data class EboardFeed(val dumped: Boolean, val settle: Boolean, val leds: String, val status: String)

/** The move the board made (UCI, "" for none), with the lights to write and the status line. */
data class EboardDetect(val move: String, val leds: String, val status: String)

/** The lights for a position (hex, "" for none) and the status line. */
data class EboardLeds(val leds: String, val status: String)

/** The Chess.com hand-off: its banner, its button, and whether the board is handed off. */
data class EboardHandoff(val banner: String, val button: String, val on: Boolean)

/** The Lichess card of Settings, and the Train › Play setup's sign-in state. */
data class LichessSettings(
    val title: String,
    val text: String,
    val connected: Boolean,
    val canPlay: Boolean,
    val waiting: Boolean,
    val buttons: List<CardButton>,
)

/** One poll of the sign-in: the card's words, whether the sign-in is done, and its error ("" for none). */
data class LichessPoll(val settings: LichessSettings, val done: Boolean, val error: String)

/** A text with its button: the sign-in need and the game to resume. */
data class PlayPrompt(val text: String, val button: String)

/** An opponent choice of the setup: its id ("seek", "friend" or "ai") and label. */
data class PlayOpponent(val id: String, val label: String)

/** A colour choice of the setup: its id and label. */
data class PlayColour(val id: String, val label: String)

/** The start button's label for each opponent. */
data class PlayButtons(val seek: String, val friend: String, val ai: String)

/** The Play on Chess.com row: its title, text and button. */
data class PlayChessCom(val title: String, val text: String, val button: String)

/** The Train › Play setup: the sign-in and resume cards, the choices and the start buttons. */
data class PlaySetup(
    val signedIn: Boolean,
    val canPlay: Boolean,
    val need: PlayPrompt?,
    val resume: PlayPrompt?,
    val title: String,
    val text: String,
    val opponents: List<PlayOpponent>,
    val clocks: List<String>,
    val defaultClock: String,
    val colours: List<PlayColour>,
    val buttons: PlayButtons,
    val chessCom: PlayChessCom,
)

/** One player of a game: the name, the clock text, and whether the clock is under 60 s. */
data class PlayPerson(val name: String, val clock: String, val low: Boolean)

/** A draw or take-back offer: its text, its two buttons and its kind ("draw" or "takeback"). */
data class PlayOffer(val text: String, val accept: String, val decline: String, val kind: String)

/** A button under the game: its id ("draw", "resign", "abort", "claim" or "website"), label and whether it is enabled. */
data class PlayAction(val id: String, val label: String, val enabled: Boolean)

/** The game's end: its result, its words, and the id of the game in Games (null when it isn't there). */
data class PlayOver(val result: String, val text: String, val gameId: Int?)

/** The foreground notification's words while the game runs. */
data class PlayNotice(val title: String, val text: String)

/**
 * The Play answer: a state ("idle", "waiting", "playing" or "over") with its words, the board, the two players, the
 * status line, an offer, the buttons, the result, the notification and the website. [error] is the words of a failed start.
 */
data class PlayView(
    val state: String,
    val waitingText: String,
    val board: Board?,
    val me: PlayPerson?,
    val opp: PlayPerson?,
    val status: Spans,
    val offer: PlayOffer?,
    val buttons: List<PlayAction>,
    val over: PlayOver?,
    val notification: PlayNotice?,
    val url: String,
    val error: String?,
)

/** The buttons of a settings card, in the core's order. */
private fun JSONObject.cardButtons(key: String = "buttons"): List<CardButton> =
    optJSONArray(key).objects().map { b -> CardButton(id = b.optString("id"), label = b.optString("label")) }

/** The player under [key] of a game view, or null when the key is missing. */
private fun JSONObject.person(key: String): PlayPerson? = optJSONObject(key)?.let { p ->
    PlayPerson(name = p.optString("name"), clock = p.optString("clock"), low = p.optBoolean("low"))
}

/** The prompt under [key] (a text and its button), or null when the key is missing or null. */
private fun JSONObject.prompt(key: String): PlayPrompt? = optJSONObject(key)?.let { p ->
    PlayPrompt(text = p.optString("text"), button = p.optString("button"))
}

/** The Pegasus's status line. */
internal fun parseEboardStatus(json: String): EboardStatus {
    val o = JSONObject(json)
    return EboardStatus(line = o.optString("line"), connected = o.optBoolean("connected"), known = o.optBoolean("known"))
}

/** The Electronic board card. */
internal fun parseEboardSettings(json: String): EboardSettings {
    val o = JSONObject(json)
    return EboardSettings(
        title = o.optString("title"),
        description = o.optString("description"),
        status = o.optString("status"),
        connected = o.optBoolean("connected"),
        known = o.optBoolean("known"),
        address = o.optString("address"),
        buttons = o.cardButtons(),
        reconnectLine = o.optString("reconnect_line"),
    )
}

/** The session the Pegasus is set up with. */
internal fun parseEboardSession(json: String): EboardSession {
    val o = JSONObject(json)
    return EboardSession(
        service = o.optString("service"),
        rx = o.optString("rx"),
        tx = o.optString("tx"),
        cccd = o.optString("cccd"),
        key = o.optString("key"),
        afterKeyMs = o.optLong("after_key_ms"),
        start = o.optJSONArray("start").strings(),
        dump = o.optString("dump"),
        dumpTries = o.optInt("dump_tries"),
        dumpEveryMs = o.optLong("dump_every_ms"),
        battery = o.optString("battery"),
        batteryEveryS = o.optLong("battery_every_s"),
        ledsOff = o.optString("leds_off"),
        settleMs = o.optLong("settle_ms"),
    )
}

/** What one notification made. */
internal fun parseEboardFeed(json: String): EboardFeed {
    val o = JSONObject(json)
    return EboardFeed(
        dumped = o.optBoolean("dumped"),
        settle = o.optBoolean("settle"),
        leds = o.optString("leds"),
        status = o.optString("status"),
    )
}

/** The move the board made after it settled. */
internal fun parseEboardDetect(json: String): EboardDetect {
    val o = JSONObject(json)
    return EboardDetect(move = o.optString("move"), leds = o.optString("leds"), status = o.optString("status"))
}

/** The lights of a position. */
internal fun parseEboardLeds(json: String): EboardLeds {
    val o = JSONObject(json)
    return EboardLeds(leds = o.optString("leds"), status = o.optString("status"))
}

/** The Chess.com hand-off's words. */
internal fun parseEboardHandoff(json: String): EboardHandoff {
    val o = JSONObject(json)
    return EboardHandoff(banner = o.optString("banner"), button = o.optString("button"), on = o.optBoolean("on"))
}

/** The Lichess card. */
internal fun parseLichessSettings(json: String): LichessSettings {
    val o = JSONObject(json)
    return LichessSettings(
        title = o.optString("title"),
        text = o.optString("text"),
        connected = o.optBoolean("connected"),
        canPlay = o.optBoolean("can_play"),
        waiting = o.optBoolean("waiting"),
        buttons = o.cardButtons(),
    )
}

/** One poll of the sign-in: the card, and whether it is done with [LichessPoll.error]. */
internal fun parseLichessPoll(json: String): LichessPoll {
    val o = JSONObject(json)
    return LichessPoll(settings = parseLichessSettings(json), done = o.optBoolean("done"), error = o.optString("error"))
}

/** The Train › Play setup. */
internal fun parsePlaySetup(json: String): PlaySetup {
    val o = JSONObject(json)
    val buttons = o.optJSONObject("buttons") ?: JSONObject()
    val chessCom = o.optJSONObject("chesscom") ?: JSONObject()
    return PlaySetup(
        signedIn = o.optBoolean("signed_in"),
        canPlay = o.optBoolean("can_play"),
        need = o.prompt("need"),
        resume = o.prompt("resume"),
        title = o.optString("title"),
        text = o.optString("text"),
        opponents = o.optJSONArray("opponents").objects().map { p ->
            PlayOpponent(id = p.optString("id"), label = p.optString("label"))
        },
        clocks = o.optJSONArray("clocks").strings(),
        defaultClock = o.optString("default_clock"),
        colours = o.optJSONArray("colours").objects().map { c ->
            PlayColour(id = c.optString("id"), label = c.optString("label"))
        },
        buttons = PlayButtons(
            seek = buttons.optString("seek"),
            friend = buttons.optString("friend"),
            ai = buttons.optString("ai"),
        ),
        chessCom = PlayChessCom(
            title = chessCom.optString("title"),
            text = chessCom.optString("text"),
            button = chessCom.optString("button"),
        ),
    )
}

/** A game's view: the state, the board, the players, the status, the offer, the buttons and the end. */
internal fun parsePlayView(json: String): PlayView {
    val o = JSONObject(json)
    return PlayView(
        state = o.optString("state"),
        waitingText = o.optString("waiting_text"),
        board = o.board(),
        me = o.person("me"),
        opp = o.person("opp"),
        status = o.optJSONArray("status").pairs(),
        offer = o.optJSONObject("offer")?.let { f ->
            PlayOffer(
                text = f.optString("text"),
                accept = f.optString("accept"),
                decline = f.optString("decline"),
                kind = f.optString("kind"),
            )
        },
        buttons = o.optJSONArray("buttons").objects().map { b ->
            PlayAction(id = b.optString("id"), label = b.optString("label"), enabled = b.optBoolean("enabled"))
        },
        over = o.optJSONObject("over")?.let { x ->
            PlayOver(
                result = x.optString("result"),
                text = x.optString("text"),
                gameId = if (x.isNull("game_id")) null else x.optInt("game_id"),
            )
        },
        notification = o.optJSONObject("notification")?.let { n ->
            PlayNotice(title = n.optString("title"), text = n.optString("text"))
        },
        url = o.optString("url"),
        error = errorOf(o),
    )
}

/** One step of the setup: its words, whether it is done, and whether it is the current one. */
data class SetupStep(val text: String, val done: Boolean, val current: Boolean)

/** The card of a Pegasus that isn't connected: its words and its buttons (ids "connect" and "screen"). */
data class NoBoard(val title: String, val text: String, val buttons: List<Choice>)

/**
 * The setup of an exercise's position on the Pegasus. [steps] are the groups of pieces with their ticks, [current] the
 * step's words and [wrong] the box of a square that must stay empty. [buttons] have the ids "all" and "screen". [done]
 * is set when the position stands. [leds] are the lights to write. [problem] is set when the call failed.
 */
data class SetupView(
    val title: String = "",
    val sub: String = "",
    val steps: List<SetupStep> = emptyList(),
    val current: Notice? = null,
    val wrong: Notice? = null,
    val note: String = "",
    val buttons: List<Choice> = emptyList(),
    val done: Notice? = null,
    val leds: String = "",
    val noBoard: NoBoard? = null,
    val problem: Problem? = null,
)

/** The start button's label and whether it is enabled. */
data class RecordStart(val label: String, val enabled: Boolean)

/**
 * The start screen of a recording: the title, the side ([sides] by id, and the chosen [side]), the opponent's name,
 * the [waiting] line ("" when the board shows the start position), the start button, the lights and the no-board card.
 */
data class RecordStartView(
    val title: String = "",
    val sides: List<Choice> = emptyList(),
    val side: String = "",
    val opponent: String = "",
    val waiting: String = "",
    val start: RecordStart = RecordStart(label = "", enabled = false),
    val leds: String = "",
    val noBoard: NoBoard? = null,
    val problem: Problem? = null,
)

/** One button under a game being recorded: its id ("takeback" or "end"), label and whether it is enabled. */
data class RecordButton(val id: String, val label: String, val enabled: Boolean)

/** A game being recorded: its board, its moves (numbered SAN), its status line, its buttons and the lights. */
data class RecordView(
    val board: Board? = null,
    val moves: List<String> = emptyList(),
    val status: String = "",
    val buttons: List<RecordButton> = emptyList(),
    val leds: String = "",
    val problem: Problem? = null,
)

/** The end of a recording: the dialog's title, its results (ids "1-0", "1/2-1/2", "0-1" or "*"), and its buttons. */
data class RecordEndView(
    val title: String = "",
    val results: List<Choice> = emptyList(),
    val save: String = "",
    val keep: String = "",
    val problem: Problem? = null,
)

/** The saved card: its words, the game's id in Games (null when it isn't there) and its buttons ("open" or "train"). */
data class RecordSavedView(
    val title: String = "",
    val text: String = "",
    val gameId: Int? = null,
    val buttons: List<Choice> = emptyList(),
    val problem: Problem? = null,
)

/**
 * The problem of a failed call: only a string "error" is one. A view's "error" object (a box of its own) is not, and
 * the view keeps its words.
 */
private fun JSONObject.failedCall(): Problem? = if (opt("error") is String) problemOf(this) else null

/** The card of a Pegasus that isn't connected, or null when the answer has none. */
private fun JSONObject.noBoard(): NoBoard? = optJSONObject("no_board")?.let { n ->
    NoBoard(title = n.optString("title"), text = n.optString("text"), buttons = n.choices("buttons"))
}

/** The setup of an exercise's position on the Pegasus. */
internal fun parseSetup(json: String): SetupView {
    val o = JSONObject(json)
    return SetupView(
        title = o.optString("title"),
        sub = o.optString("sub"),
        steps = o.optJSONArray("steps").objects().map { s ->
            SetupStep(text = s.optString("text"), done = s.optBoolean("done"), current = s.optBoolean("current"))
        },
        current = o.notice("current"),
        wrong = o.notice("wrong"),
        note = o.optString("note"),
        buttons = o.choices("buttons"),
        done = o.notice("done"),
        leds = o.optString("leds"),
        noBoard = o.noBoard(),
        problem = o.failedCall(),
    )
}

/** The start screen of a recording. */
internal fun parseRecordStart(json: String): RecordStartView {
    val o = JSONObject(json)
    val start = o.optJSONObject("start") ?: JSONObject()
    return RecordStartView(
        title = o.optString("title"),
        sides = o.choices("sides"),
        side = o.optString("side"),
        opponent = o.optString("opponent"),
        waiting = o.optString("waiting"),
        start = RecordStart(label = start.optString("label"), enabled = start.optBoolean("enabled")),
        leds = o.optString("leds"),
        noBoard = o.noBoard(),
        problem = o.failedCall(),
    )
}

/** A game being recorded: its board, moves, status and buttons. */
internal fun parseRecord(json: String): RecordView {
    val o = JSONObject(json)
    return RecordView(
        board = o.board(),
        moves = o.optJSONArray("moves").strings(),
        status = o.optString("status"),
        buttons = o.optJSONArray("buttons").objects().map { b ->
            RecordButton(id = b.optString("id"), label = b.optString("label"), enabled = b.optBoolean("enabled"))
        },
        leds = o.optString("leds"),
        problem = o.failedCall(),
    )
}

/** The end of a recording: the dialog's title, results and buttons. */
internal fun parseRecordEnd(json: String): RecordEndView {
    val o = JSONObject(json)
    return RecordEndView(
        title = o.optString("title"),
        results = o.choices("results"),
        save = o.optString("save"),
        keep = o.optString("keep"),
        problem = o.failedCall(),
    )
}

/** The saved card of a recording: its words, the game's id and its buttons. */
internal fun parseRecordSaved(json: String): RecordSavedView {
    val o = JSONObject(json)
    return RecordSavedView(
        title = o.optString("title"),
        text = o.optString("text"),
        gameId = o.optIntOrNull("game_id"),
        buttons = o.choices("buttons"),
        problem = o.failedCall(),
    )
}

/** The Progress screen's scope line: what counts, what doesn't, and the line that says where to change it. */
data class ProgressScope(val head: String, val rest: String, val change: String)

/** A range of games the Progress screen can show: its id (the number of games, 0 for all games) and its label. */
data class RangeChoice(val id: Int, val label: String)

/**
 * The coach card at the top of Progress. With a review it has its [headline], [date] and [button]; without one,
 * only the [title] and [text] (button "").
 */
data class CoachCard(val title: String, val headline: String, val date: String, val button: String, val text: String)

/** One tile of Progress: its title, value and sub line. [good] is true or false for a change, null for neutral. */
data class ProgressTile(val title: String, val value: String, val sub: String, val good: Boolean?)

/** One point of a chart line: x, y and the point's label. */
data class ChartPoint(val x: Double, val y: Double, val label: String)

/** One line of a chart: its name, its colour ("#338ced") and its points. */
data class ChartSeries(val name: String, val color: String, val points: List<ChartPoint>)

/** A chart of Progress: its title, its text and its lines (none when there is nothing to chart). */
data class ProgressChart(val title: String, val text: String, val series: List<ChartSeries>)

/** One row of a bar list: its label, its value (the bar's length) and its text. */
data class BarRow(val label: String, val value: Double, val text: String)

/** A bar list of Progress: its id, title, text, the words for none, and its rows. */
data class BarList(val id: String, val title: String, val text: String, val empty: String, val rows: List<BarRow>)

/** One opening of the Openings list: its name and its line of numbers. */
data class OpeningRow(val title: String, val line: String)

/** The Openings list: its title, text and rows. */
data class OpeningsList(val title: String, val text: String, val rows: List<OpeningRow>)

/**
 * One recent mistake: its title (date and opponent), its line, the game and ply to open, and the judgement's colour
 * ("#fbb315" and the like).
 */
data class MistakeRow(val title: String, val line: String, val gameId: Int, val ply: Int, val color: String)

/** The recent mistakes list: its title, text and rows. */
data class RecentList(val title: String, val text: String, val rows: List<MistakeRow>)

/**
 * The Getting better card: its title and text, and what clearly improved, each a name and its numbers. [good] is
 * whether there is something.
 */
data class BetterCard(val title: String, val text: String, val good: Boolean, val rows: List<Praise>)

/** One of your best moves: the move with its mark, its line, and the game and ply to open. */
data class BestRow(val move: String, val line: String, val gameId: Int, val ply: Int)

/** The best moves list: its title, text and rows. */
data class BestList(val title: String, val text: String, val rows: List<BestRow>)

/**
 * The Progress screen: its scope, the filters (the [tcs] and [ranges], with the ones chosen as [tc] and [last]), the
 * empty state, the coach card, the tiles, the three charts, the bar lists, the openings and the recent mistakes.
 * [problem] is set when the call failed.
 */
data class ProgressView(
    val title: String = "",
    val scope: ProgressScope = ProgressScope("", "", ""),
    val tcs: List<Choice> = emptyList(),
    val tc: String = "all",
    val ranges: List<RangeChoice> = emptyList(),
    val last: Int = 20,
    val empty: Empty? = null,
    val coach: CoachCard? = null,
    val tiles: List<ProgressTile> = emptyList(),
    val rating: ProgressChart? = null,
    val errors: ProgressChart? = null,
    val accuracy: ProgressChart? = null,
    val bars: List<BarList> = emptyList(),
    val openings: OpeningsList? = null,
    val recent: RecentList? = null,
    val problem: Problem? = null,
    val better: BetterCard? = null,
    val best: BestList? = null,
    val swings: SwingsCard? = null,
)

/** One game of the winning and lost positions: its title, its line, whether it went well, and the move to open. */
data class SwingRow(val title: String, val line: String, val good: Boolean, val gameId: Int, val ply: Int)

/** One count of the winning and lost positions ("You won 2 of the 5 games…"), and its games under their [label]. */
data class SwingGroup(val line: String, val good: Boolean, val label: String, val rows: List<SwingRow>)

/** The winning and lost positions: their title, what counts, the two counts, and the button to Play it out ("" for none). */
data class SwingsCard(val title: String, val text: String, val groups: List<SwingGroup>, val button: String)

/** One weakness of a coach review: its number (from 1), its title, its evidence and its fix. */
data class Weakness(val n: Int, val title: String, val evidence: String, val fix: String)

/** This week's box of a coach review: its title, the focus and the puzzle theme line. */
data class ReviewWeek(val title: String, val focus: String, val theme: String)

/** One suggested plan change: its summary, reason, its "What exactly" line ("" for none) and its state words. */
data class PlanChange(val summary: String, val reason: String, val detail: String, val state: String)

/** The suggested plan changes of a review: their title and rows. */
data class PlanChanges(val title: String, val rows: List<PlanChange>)

/** The training phase of a review: its title and its sentence. */
data class TrainingPhase(val title: String, val text: String)

/** One book, course or other resource of a review: its title, its line and its url ("" when none). */
data class ReviewResource(val title: String, val text: String, val url: String)

/** The resources of a review: their title and rows. */
data class ReviewResources(val title: String, val rows: List<ReviewResource>)

/** One older review of the list: its uid, its date and its headline. */
data class OlderReview(val uid: String, val date: String, val headline: String)

/**
 * One coach review to read. [assessment] has one list of styled spans per paragraph. [changes] and [resources] are null
 * when the review has none. [problem] is set when the review isn't there.
 */
data class CoachReview(
    val title: String = "",
    val date: String = "",
    val headline: String = "",
    val assessment: List<Spans> = emptyList(),
    val weaknesses: List<Weakness> = emptyList(),
    val week: ReviewWeek? = null,
    val changes: PlanChanges? = null,
    val phase: TrainingPhase? = null,
    val resources: ReviewResources? = null,
    val older: List<OlderReview> = emptyList(),
    val problem: Problem? = null,
)

/** The home-screen card's lines: its title, the cards due and the tasks of the day. [problem] is set when the call failed. */
data class WidgetView(val title: String = "", val cards: String = "", val tasks: String = "", val problem: Problem? = null)

/** The value of [key] as a boolean, or null when it is missing or JSON null. */
private fun JSONObject.optBooleanOrNull(key: String): Boolean? = if (isNull(key)) null else optBoolean(key)

/** The chart points of a JSON array of [x, y, label] arrays, or none when the array is missing. */
private fun JSONArray?.chartPoints(): List<ChartPoint> =
    if (this == null) emptyList() else (0 until length()).map { i ->
        val p = getJSONArray(i)
        ChartPoint(x = p.optDouble(0), y = p.optDouble(1), label = p.optString(2))
    }

/** The chart under [key], or null when the key is missing. */
private fun JSONObject.chart(key: String): ProgressChart? = optJSONObject(key)?.let { c ->
    ProgressChart(
        title = c.optString("title"),
        text = c.optString("text"),
        series = c.optJSONArray("series").objects().map { s ->
            ChartSeries(name = s.optString("name"), color = s.optString("color"), points = s.optJSONArray("points").chartPoints())
        },
    )
}

/** The Progress screen. An error answer gives its problem and nothing else. */
internal fun parseProgress(json: String): ProgressView {
    val o = JSONObject(json)
    val problem = problemOf(o)
    if (problem != null) return ProgressView(problem = problem)
    val scope = o.optJSONObject("scope") ?: JSONObject()
    val coach = o.optJSONObject("coach")
    return ProgressView(
        title = o.optString("title"),
        scope = ProgressScope(head = scope.optString("head"), rest = scope.optString("rest"), change = scope.optString("change")),
        tcs = o.optJSONArray("tcs").objects().map { c -> Choice(id = c.optString("id"), label = c.optString("label")) },
        tc = o.optString("tc", "all"),
        ranges = o.optJSONArray("ranges").objects().map { r -> RangeChoice(id = r.optInt("id"), label = r.optString("label")) },
        last = o.optInt("last", 20),
        empty = o.empty(),
        coach = coach?.let { c ->
            CoachCard(
                title = c.optString("title"),
                headline = c.optString("headline"),
                date = c.optString("date"),
                button = c.optString("button"),
                text = c.optString("text"),
            )
        },
        tiles = o.optJSONArray("tiles").objects().map { t ->
            ProgressTile(title = t.optString("title"), value = t.optString("value"), sub = t.optString("sub"), good = t.optBooleanOrNull("good"))
        },
        better = o.optJSONObject("better")?.let { b ->
            BetterCard(
                title = b.optString("title"),
                text = b.optString("text"),
                good = b.optBoolean("good"),
                rows = b.optJSONArray("rows").objects().map { r -> Praise(title = r.optString("title"), text = r.optString("text")) },
            )
        },
        best = o.optJSONObject("best")?.let { b ->
            BestList(
                title = b.optString("title"),
                text = b.optString("text"),
                rows = b.optJSONArray("rows").objects().map { r ->
                    BestRow(move = r.optString("move"), line = r.optString("line"), gameId = r.optInt("game_id"), ply = r.optInt("ply"))
                },
            )
        },
        swings = o.optJSONObject("swings")?.let { s ->
            SwingsCard(
                title = s.optString("title"),
                text = s.optString("text"),
                groups = s.optJSONArray("groups").objects().map { g ->
                    SwingGroup(
                        line = g.optString("line"),
                        good = g.optBoolean("good"),
                        label = g.optString("label"),
                        rows = g.optJSONArray("rows").objects().map { r ->
                            SwingRow(
                                title = r.optString("title"),
                                line = r.optString("line"),
                                good = r.optBoolean("good"),
                                gameId = r.optInt("game_id"),
                                ply = r.optInt("ply"),
                            )
                        },
                    )
                },
                button = s.optString("button"),
            )
        },
        rating = o.chart("rating"),
        errors = o.chart("errors"),
        accuracy = o.chart("accuracy"),
        bars = o.optJSONArray("bars").objects().map { b ->
            BarList(
                id = b.optString("id"),
                title = b.optString("title"),
                text = b.optString("text"),
                empty = b.optString("empty"),
                rows = b.optJSONArray("rows").objects().map { r ->
                    BarRow(label = r.optString("label"), value = r.optDouble("value", 0.0), text = r.optString("text"))
                },
            )
        },
        openings = o.optJSONObject("openings")?.let { x ->
            OpeningsList(
                title = x.optString("title"),
                text = x.optString("text"),
                rows = x.optJSONArray("rows").objects().map { r -> OpeningRow(title = r.optString("title"), line = r.optString("line")) },
            )
        },
        recent = o.optJSONObject("recent")?.let { x ->
            RecentList(
                title = x.optString("title"),
                text = x.optString("text"),
                rows = x.optJSONArray("rows").objects().map { r ->
                    MistakeRow(
                        title = r.optString("title"),
                        line = r.optString("line"),
                        gameId = r.optInt("game_id"),
                        ply = r.optInt("ply"),
                        color = r.optString("color"),
                    )
                },
            )
        },
    )
}

/** One coach review to read. An error answer (no review, or that review isn't on the phone) gives its problem. */
internal fun parseCoachReview(json: String): CoachReview {
    val o = JSONObject(json)
    val problem = problemOf(o)
    if (problem != null) return CoachReview(problem = problem)
    return CoachReview(
        title = o.optString("title"),
        date = o.optString("date"),
        headline = o.optString("headline"),
        assessment = o.optJSONArray("assessment").let { paragraphs ->
            if (paragraphs == null) emptyList() else (0 until paragraphs.length()).map { paragraphs.getJSONArray(it).pairs() }
        },
        weaknesses = o.optJSONArray("weaknesses").objects().map { w ->
            Weakness(n = w.optInt("n"), title = w.optString("title"), evidence = w.optString("evidence"), fix = w.optString("fix"))
        },
        week = o.optJSONObject("week")?.let { w ->
            ReviewWeek(title = w.optString("title"), focus = w.optString("focus"), theme = w.optString("theme"))
        },
        changes = o.optJSONObject("changes")?.let { c ->
            PlanChanges(
                title = c.optString("title"),
                rows = c.optJSONArray("rows").objects().map { r ->
                    PlanChange(summary = r.optString("summary"), reason = r.optString("reason"), detail = r.optString("detail"), state = r.optString("state"))
                },
            )
        },
        phase = o.optJSONObject("phase")?.let { p -> TrainingPhase(title = p.optString("title"), text = p.optString("text")) },
        resources = o.optJSONObject("resources")?.let { x ->
            ReviewResources(
                title = x.optString("title"),
                rows = x.optJSONArray("rows").objects().map { r ->
                    ReviewResource(title = r.optString("title"), text = r.optString("text"), url = r.optString("url"))
                },
            )
        },
        older = o.optJSONArray("older").objects().map { x ->
            OlderReview(uid = x.optString("uid"), date = x.optString("date"), headline = x.optString("headline"))
        },
    )
}

/** The home-screen card's lines. An error answer gives its problem and no lines. */
internal fun parseWidget(json: String): WidgetView {
    val o = JSONObject(json)
    val problem = problemOf(o)
    if (problem != null) return WidgetView(problem = problem)
    return WidgetView(title = o.optString("title"), cards = o.optString("cards"), tasks = o.optString("tasks"))
}
