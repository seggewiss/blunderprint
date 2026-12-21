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

/** What the Today screen shows. */
data class Today(
    val date: String, val dueLine: String, val minutesLine: String, val gamesLine: String,
    val tasks: List<PlanTask>, val restDay: String, val weekLine: String, val weekMinutes: Int, val weekGoal: Int,
    val focusTitle: String, val focusText: String, val problem: Problem?,
)

/** Returns the problem when the answer is an error, else null. */
internal fun problemOf(o: JSONObject): Problem? =
    if (o.has("error")) Problem(o.optString("error"), o.optString("text")) else null

/** The objects of a JSON array, or none when the array is missing. */
private fun JSONArray?.objects(): List<JSONObject> =
    if (this == null) emptyList() else (0 until length()).map { getJSONObject(it) }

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
            date = "", dueLine = "", minutesLine = "", gamesLine = "", tasks = emptyList(), restDay = "",
            weekLine = "", weekMinutes = 0, weekGoal = 0, focusTitle = "", focusText = "", problem = problem,
        )
    }
    val tasks = o.optJSONArray("tasks").objects().map { t ->
        PlanTask(id = t.optInt("id"), title = t.optString("title"), minutes = t.optInt("minutes"), done = t.optBoolean("done"))
    }
    return Today(
        date = o.optString("date"),
        dueLine = o.optString("due_line"),
        minutesLine = o.optString("minutes_line"),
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
