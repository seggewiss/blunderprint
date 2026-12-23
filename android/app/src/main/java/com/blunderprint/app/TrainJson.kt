// Train: the Drill, the Puzzles, the Endgames and the exercises on your own games (mobile_train.py,
// mobile_puzzles.py, mobile_endgames.py, mobile_own.py).
package com.blunderprint.app

import org.json.JSONObject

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

/** The categories a card can change to. */
internal fun parseCategories(json: String): Categories {
    val o = JSONObject(json)
    return Categories(categories = o.optJSONArray("categories").strings(), current = o.optString("current"))
}
