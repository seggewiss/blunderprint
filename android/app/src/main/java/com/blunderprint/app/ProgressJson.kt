// Progress and the coach's review (mobile_progress.py).
package com.blunderprint.app

import org.json.JSONArray
import org.json.JSONObject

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
