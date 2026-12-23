// The Games list and an open game (mobile_games.py).
package com.blunderprint.app

import org.json.JSONArray
import org.json.JSONObject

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
