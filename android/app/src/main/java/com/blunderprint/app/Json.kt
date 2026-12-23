// What every answer of the Python core shares: its problem, a board, styled text, and the readers of JSON values.
// Each area's own answers are in the other *Json.kt files.
package com.blunderprint.app

import org.json.JSONArray
import org.json.JSONObject

/** An error answer from the Python core: `error` is the kind, `text` the words to show. */
data class Problem(val error: String, val text: String)

/** A card that says what went well: its title and text. */
data class Praise(val title: String, val text: String)

/** Styled text from the core: [style, text] pairs. Styles are words: "b" bold, and one colour (good, warning, ...). */
typealias Spans = List<Pair<String, String>>

/** A board: its picture, whether black is at the bottom, the moves you may make (none when it isn't your turn). */
data class Board(
    val svg: String, val fen: String, val flip: Boolean, val legal: List<String>, val promotion: String,
)

/** Whose turn it is, and the last move ([last] is null at the start of a puzzle). */
data class Turn(val color: String, val text: String, val last: String?)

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
internal fun JSONArray?.objects(): List<JSONObject> =
    if (this == null) emptyList() else (0 until length()).map { getJSONObject(it) }

/** The strings of a JSON array, or none when the array is missing. */
internal fun JSONArray?.strings(): List<String> =
    if (this == null) emptyList() else (0 until length()).map { optString(it) }

/** The [a, b] pairs of a JSON array (styled text, or key and label), or none when the array is missing. */
internal fun JSONArray?.pairs(): List<Pair<String, String>> =
    if (this == null) emptyList() else (0 until length()).map { i ->
        val part = getJSONArray(i)
        part.optString(0) to part.optString(1)
    }

/** The value of [key] as text, or null when it is missing or JSON null. */
internal fun JSONObject.optStringOrNull(key: String): String? =
    if (isNull(key)) null else optString(key).ifEmpty { null }

internal fun JSONObject.board(): Board? = optJSONObject("board")?.let { b ->
    Board(
        svg = b.optString("svg"),
        fen = b.optString("fen"),
        flip = b.optBoolean("flip"),
        legal = b.optJSONArray("legal").strings(),
        promotion = b.optString("promotion", "queen"),
    )
}

internal fun JSONObject.turn(): Turn? = optJSONObject("turn")?.let { t ->
    Turn(color = t.optString("color"), text = t.optString("text"), last = t.optStringOrNull("last"))
}

internal fun JSONObject.praise(): Praise? = optJSONObject("praise")?.let { p ->
    Praise(title = p.optString("title"), text = p.optString("text"))
}

/** The words of an answer that has a "message" (such as the endgames' Done for today), or of its error. */
internal fun parseMessage(json: String): String {
    val o = JSONObject(json)
    return o.optString("message").ifEmpty { errorOf(o) ?: "" }
}

/** A PGN and its name. */
internal fun parsePgn(json: String): Pgn {
    val o = JSONObject(json)
    return Pgn(pgn = o.optString("pgn"), name = o.optString("name"))
}

/** One choice of a list of buttons, chips or the piece palette: its id and its label. */
data class Choice(val id: String, val label: String)

/** A card's words: its title and its text. */
data class Notice(val title: String, val text: String)

/** One choice of an object list: [id] and [label] of each object of the array [key]. */
internal fun JSONObject.choices(key: String): List<Choice> =
    optJSONArray(key).objects().map { c -> Choice(id = c.optString("id"), label = c.optString("label")) }

/** The title and text of the object at [key], or null when it is missing. */
internal fun JSONObject.notice(key: String): Notice? =
    optJSONObject(key)?.let { n -> Notice(title = n.optString("title"), text = n.optString("text")) }

/** The int of [key], or null when the key is missing or JSON null. */
internal fun JSONObject.optIntOrNull(key: String): Int? = if (isNull(key)) null else optInt(key)

/** The card of a Pegasus that isn't connected: its words and its buttons (ids "connect" and "screen"). */
data class NoBoard(val title: String, val text: String, val buttons: List<Choice>)

/**
 * The problem of a failed call: only a string "error" is one. A view's "error" object (a box of its own) is not, and
 * the view keeps its words.
 */
internal fun JSONObject.failedCall(): Problem? = if (opt("error") is String) problemOf(this) else null

/** The card of a Pegasus that isn't connected, or null when the answer has none. */
internal fun JSONObject.noBoard(): NoBoard? = optJSONObject("no_board")?.let { n ->
    NoBoard(title = n.optString("title"), text = n.optString("text"), buttons = n.choices("buttons"))
}

/** The value of [key] as a boolean, or null when it is missing or JSON null. */
internal fun JSONObject.optBooleanOrNull(key: String): Boolean? = if (isNull(key)) null else optBoolean(key)

/** The words of an empty state. */
data class Empty(val title: String, val text: String)

internal fun JSONObject.empty(): Empty? = optJSONObject("empty")?.let { e ->
    Empty(title = e.optString("title"), text = e.optString("text"))
}
