// Joining a library, the sync and the Settings screen's analysis card (mobile.py, mobile_analysis.py).
package com.blunderprint.app

import org.json.JSONObject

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

/** The Analysis switch on the Sync and devices screen: whether it is on, its title, its help and its status line. */
data class AnalysisSettings(val enabled: Boolean, val title: String, val help: String, val status: String)

/** The answer to one analysis run: how many games it analysed, skipped, and the cards it made. */
data class AnalysisRun(val analysed: Int, val skipped: Int, val cards: Int, val status: String)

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
