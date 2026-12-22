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

/** The answer to one sync round. */
data class RoundResult(val state: String, val message: String)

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
data class PlanTask(val id: Int, val title: String, val minutes: Int, val done: Boolean)

/** What the Today screen shows. [due] is how many drill cards are due. */
data class Today(
    val date: String, val heroTitle: String, val heroLine: String, val due: Int, val gamesLine: String,
    val tasks: List<PlanTask>, val restDay: String, val weekLine: String, val weekMinutes: Int, val weekGoal: Int,
    val focusTitle: String, val focusText: String, val problem: Problem?,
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

/** The Puzzles' answer. [summary] and [logged] are filled when the session is done. */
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
data class TrainMenu(val drillLine: String, val puzzlesLine: String, val endgamesLine: String, val waitingLine: String)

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

/** The Session done screen: the heading, the summary and the logged line. */
data class SessionDone(val heading: String, val summary: String, val logged: String)

/** The kinds of mistake the Drill can change a card to, and the current one. */
data class Categories(val categories: List<String>, val current: String)

/** The PGN of a card or puzzle, and its name for the share sheet. */
data class Pgn(val pgn: String, val name: String)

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
    return RoundResult(state = o.optString("state"), message = o.optString("message"))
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
        PlanTask(id = t.optInt("id"), title = t.optString("title"), minutes = t.optInt("minutes"), done = t.optBoolean("done"))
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
    )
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
