// Today, the Plan and the home-screen card (mobile.py, mobile_plan.py, mobile_widget.py).
package com.blunderprint.app

import org.json.JSONObject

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

/** What the Today screen shows. [due] is how many drill cards are due, [bestMove] null when the week has none. */
data class Today(
    val date: String, val heroTitle: String, val heroLine: String, val due: Int, val gamesLine: String,
    val tasks: List<PlanTask>, val restDay: String, val weekLine: String, val weekMinutes: Int, val weekGoal: Int,
    val focusTitle: String, val focusText: String, val problem: Problem?, val bestMove: BestMove? = null,
    val pick: DayPick? = null,
)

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

/** The home-screen card's lines: its title, the cards due and the tasks of the day. [problem] is set when the call failed. */
data class WidgetView(val title: String = "", val cards: String = "", val tasks: String = "", val problem: Problem? = null)

/** The home-screen card's lines. An error answer gives its problem and no lines. */
internal fun parseWidget(json: String): WidgetView {
    val o = JSONObject(json)
    val problem = problemOf(o)
    if (problem != null) return WidgetView(problem = problem)
    return WidgetView(title = o.optString("title"), cards = o.optString("cards"), tasks = o.optString("tasks"))
}
