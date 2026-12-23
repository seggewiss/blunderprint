package com.blunderprint.app.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.BarList
import com.blunderprint.app.BestList
import com.blunderprint.app.BetterCard
import com.blunderprint.app.ChartSeries
import com.blunderprint.app.CoachCard
import com.blunderprint.app.OpeningsList
import com.blunderprint.app.ProgressChart
import com.blunderprint.app.ProgressTile
import com.blunderprint.app.ProgressView
import com.blunderprint.app.RecentList
import com.blunderprint.app.SwingsCard

/**
 * The Progress place: the scope line and the change line, the filters ([onTimeControl] with a time control's id,
 * [onRange] with a range's id), the coach card (its button calls [onCoach]), the tiles two to a row, the three charts,
 * the bar lists, the openings and the recent mistakes. Between the tiles and the charts: what is getting better and your
 * best moves. A tap on a best move or a mistake calls [onMove] with the game's id and the ply. The places bar opens Today, Train, Games and Plan. [view] is null while loading. The screen scrolls.
 */
@Composable
fun ProgressScreen(
    view: ProgressView?,
    onTimeControl: (String) -> Unit,
    onRange: (Int) -> Unit,
    onCoach: () -> Unit,
    onMove: (Int, Int) -> Unit,
    onToday: () -> Unit,
    onTrain: () -> Unit,
    onGames: () -> Unit,
    onPlan: () -> Unit,
    onPlayOut: () -> Unit = {},
) {
    Scaffold(
        containerColor = BackgroundColor,
        bottomBar = {
            PlacesBar(
                selected = Place.PROGRESS,
                onToday = onToday,
                onTrain = onTrain,
                onGames = onGames,
                onProgress = {},
                onPlan = onPlan,
            )
        },
    ) { padding ->
        Column(
            Modifier
                .fillMaxSize()
                .padding(padding)
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            if (view == null) {
                Box(Modifier.fillMaxWidth().padding(top = 48.dp), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(color = ProgressColor)
                }
            } else {
                view.problem?.let { problem ->
                    Card { Text(problem.text, fontSize = 14.sp, color = CriticalTextColor) }
                }
                Text(view.title, fontSize = 24.sp, fontWeight = FontWeight.Bold, color = TextColor)
                Text(
                    listOf(view.scope.head, view.scope.rest).filter { it.isNotEmpty() }.joinToString(" "),
                    fontSize = 14.sp,
                    color = TextColor,
                )
                Text(view.scope.change, fontSize = 13.sp, color = Text2Color)
                view.coach?.let { coach -> CoachBox(coach = coach, onCoach = onCoach) }
                Filters(view = view, onTimeControl = onTimeControl, onRange = onRange)
                view.empty?.let { empty ->
                    Card {
                        Text(empty.title, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
                        Text(empty.text, fontSize = 14.sp, color = Text2Color)
                    }
                }
                view.tiles.chunked(2).forEach { pair ->
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        pair.forEach { tile -> TileCard(tile = tile, modifier = Modifier.weight(1f)) }
                        if (pair.size == 1) Spacer(Modifier.weight(1f))
                    }
                }
                view.better?.let { card -> BetterBox(card = card) }
                view.best?.let { list -> BestBox(list = list, onMove = onMove) }
                view.swings?.let { card -> SwingsBox(card = card, onMove = onMove, onPlayOut = onPlayOut) }
                view.rating?.let { chart -> ChartBox(chart = chart) }
                view.errors?.let { chart -> ChartBox(chart = chart) }
                view.accuracy?.let { chart -> ChartBox(chart = chart) }
                view.bars.forEach { list -> BarBox(list = list) }
                view.openings?.let { list -> OpeningsBox(list = list) }
                view.recent?.let { list -> RecentBox(list = list, onRecent = onMove) }
            }
        }
    }
}

/** The coach's card: "Coach's review" with its headline, date and "Read it" when a review exists, else the words for none. */
@Composable
private fun CoachBox(coach: CoachCard, onCoach: () -> Unit) {
    Card(background = AccentSoftColor, border = AccentLineColor) {
        Text(coach.title, fontSize = 15.sp, fontWeight = FontWeight.Bold, color = TextColor)
        if (coach.button.isEmpty()) {
            Text(coach.text, fontSize = 14.sp, color = Text2Color)
        } else {
            Text(coach.headline, fontSize = 15.sp, color = TextColor)
            Text(coach.date, fontSize = 13.sp, color = Text2Color)
            Spacer(Modifier.height(6.dp))
            PrimaryButton(text = coach.button, onClick = onCoach)
        }
    }
}

/** The time control chips (in a row that scrolls when they don't fit) and the range chips, with the chosen ones selected. */
@Composable
private fun Filters(view: ProgressView, onTimeControl: (String) -> Unit, onRange: (Int) -> Unit) {
    Row(
        Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        view.tcs.forEach { tc ->
            Segment(
                label = tc.label,
                selected = tc.id == view.tc,
                onClick = { onTimeControl(tc.id) },
                modifier = Modifier,
            )
        }
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        view.ranges.forEach { range ->
            Segment(
                label = range.label,
                selected = range.id == view.last,
                onClick = { onRange(range.id) },
                modifier = Modifier.weight(1f),
            )
        }
    }
}

/** One tile: its title, its value and its sub line, in green for a good change, red for a bad one, grey for neutral. */
@Composable
private fun TileCard(tile: ProgressTile, modifier: Modifier) {
    Card(modifier = modifier) {
        Text(tile.title, fontSize = 13.sp, color = Text2Color)
        Text(tile.value, fontSize = 22.sp, fontWeight = FontWeight.Bold, color = TextColor)
        if (tile.sub.isNotEmpty()) {
            Text(
                tile.sub,
                fontSize = 12.sp,
                color = when (tile.good) {
                    true -> GoodTextColor
                    false -> CriticalTextColor
                    null -> Text2Color
                },
            )
        }
    }
}

/** What is getting better: green with its rows when something clearly improved, else a plain card with the words for none. */
@Composable
private fun BetterBox(card: BetterCard) {
    Card(
        background = if (card.good) GoodSoftColor else SurfaceColor,
        border = if (card.good) GoodLineColor else LineColor,
    ) {
        Text(card.title, fontSize = 15.sp, fontWeight = FontWeight.Bold, color = TextColor)
        Text(card.text, fontSize = 13.sp, color = if (card.good) GoodText2Color else Text2Color)
        card.rows.forEach { row ->
            Text(spansText(listOf("good b" to "${row.title}: ", "" to row.text)), fontSize = 14.sp, color = TextColor)
        }
    }
}

/** Your best moves, newest first: the move in green and its line. A tap calls [onMove] with the game and the ply. */
@Composable
private fun BestBox(list: BestList, onMove: (Int, Int) -> Unit) {
    Card {
        Text(list.title, fontSize = 15.sp, fontWeight = FontWeight.Bold, color = TextColor)
        Text(list.text, fontSize = 13.sp, color = Text2Color)
        Spacer(Modifier.height(6.dp))
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            list.rows.forEach { row ->
                Column(
                    Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(8.dp))
                        .background(Surface2Color)
                        .clickable(role = Role.Button, onClick = { onMove(row.gameId, row.ply) })
                        .padding(horizontal = 12.dp, vertical = 10.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    Text(row.move, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = GoodTextColor)
                    Text(row.line, fontSize = 13.sp, color = Text2Color)
                }
            }
        }
    }
}

/**
 * The winning and lost positions: how many won games you won and how many lost ones you saved, with the games behind
 * them. A tap on a game calls [onMove]; the button goes to Play it out ([onPlayOut]).
 */
@Composable
private fun SwingsBox(card: SwingsCard, onMove: (Int, Int) -> Unit, onPlayOut: () -> Unit) {
    Card {
        Text(card.title, fontSize = 15.sp, fontWeight = FontWeight.Bold, color = TextColor)
        Text(card.text, fontSize = 13.sp, color = Text2Color)
        card.groups.forEach { group ->
            Spacer(Modifier.height(10.dp))
            Text(
                group.line,
                fontSize = 15.sp,
                fontWeight = FontWeight.SemiBold,
                color = if (group.good) GoodTextColor else TextColor,
            )
            if (group.rows.isNotEmpty()) {
                Text(group.label, fontSize = 13.sp, color = Text2Color, modifier = Modifier.padding(vertical = 6.dp))
            }
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                group.rows.forEach { row ->
                    Column(
                        Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(8.dp))
                            .background(Surface2Color)
                            .clickable(role = Role.Button, onClick = { onMove(row.gameId, row.ply) })
                            .padding(horizontal = 12.dp, vertical = 10.dp),
                        verticalArrangement = Arrangement.spacedBy(4.dp),
                    ) {
                        Text(
                            row.title,
                            fontSize = 15.sp,
                            fontWeight = FontWeight.SemiBold,
                            color = if (row.good) GoodTextColor else TextColor,
                        )
                        Text(row.line, fontSize = 13.sp, color = Text2Color)
                    }
                }
            }
        }
        if (card.button.isNotEmpty()) {
            Spacer(Modifier.height(12.dp))
            SecondaryButton(text = card.button, onClick = onPlayOut)
        }
    }
}

/** A chart: its title, its text, its lines and the legend of the lines. */
@Composable
private fun ChartBox(chart: ProgressChart) {
    Card {
        Text(chart.title, fontSize = 15.sp, fontWeight = FontWeight.Bold, color = TextColor)
        Text(chart.text, fontSize = 13.sp, color = Text2Color)
        if (chart.series.isNotEmpty()) {
            LineChart(series = chart.series)
            Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                chart.series.forEach { line ->
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Box(Modifier.size(10.dp).clip(CircleShape).background(hexColor(line.color))) {}
                        Text(line.name, fontSize = 13.sp, color = Text2Color)
                    }
                }
            }
        }
    }
}

/**
 * The lines of a chart, scaled to the box: x and y each run from their smallest to their largest value, and y grows
 * upwards. Each line is drawn in its own colour from the core.
 */
@Composable
private fun LineChart(series: List<ChartSeries>) {
    val points = series.flatMap { it.points }
    if (points.isEmpty()) return
    val minX = points.minOf { it.x }
    val maxX = points.maxOf { it.x }
    val minY = points.minOf { it.y }
    val maxY = points.maxOf { it.y }
    val spanX = (maxX - minX).takeIf { it > 0 } ?: 1.0
    val spanY = (maxY - minY).takeIf { it > 0 } ?: 1.0
    Canvas(Modifier.fillMaxWidth().height(160.dp)) {
        series.forEach { line ->
            val path = Path()
            line.points.forEachIndexed { i, p ->
                val x = ((p.x - minX) / spanX * size.width).toFloat()
                val y = (size.height - (p.y - minY) / spanY * size.height).toFloat()
                if (i == 0) path.moveTo(x, y) else path.lineTo(x, y)
            }
            drawPath(path = path, color = hexColor(line.color), style = Stroke(width = 2.dp.toPx()))
        }
    }
}

/** A bar list: its title, its text, and a row per item with its text and a bar as long as its share of the largest. */
@Composable
private fun BarBox(list: BarList) {
    Card {
        Text(list.title, fontSize = 15.sp, fontWeight = FontWeight.Bold, color = TextColor)
        Text(list.text, fontSize = 13.sp, color = Text2Color)
        if (list.rows.isEmpty()) {
            if (list.empty.isNotEmpty()) Text(list.empty, fontSize = 14.sp, color = Text2Color)
        } else {
            val largest = list.rows.maxOf { it.value }.takeIf { it > 0 } ?: 1.0
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                list.rows.forEach { row ->
                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                            Text(row.label, fontSize = 14.sp, color = TextColor, modifier = Modifier.weight(1f))
                            Text(row.text, fontSize = 13.sp, color = Text2Color)
                        }
                        Box(Modifier.fillMaxWidth().height(6.dp).clip(RoundedCornerShape(3.dp)).background(Surface2Color)) {
                            Box(
                                Modifier
                                    .fillMaxWidth((row.value / largest).toFloat().coerceIn(0f, 1f))
                                    .height(6.dp)
                                    .background(AccentColor),
                            )
                        }
                    }
                }
            }
        }
    }
}

/** The openings: a card per title, with the line of numbers under it. */
@Composable
private fun OpeningsBox(list: OpeningsList) {
    Card {
        Text(list.title, fontSize = 15.sp, fontWeight = FontWeight.Bold, color = TextColor)
        Text(list.text, fontSize = 13.sp, color = Text2Color)
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            list.rows.forEach { row ->
                Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(row.title, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = TextColor)
                    Text(row.line, fontSize = 13.sp, color = Text2Color)
                }
            }
        }
    }
}

/**
 * The recent mistakes, newest first. Each row is a tap target: its title (date and opponent) and its line (the move,
 * its category and the better move) in the judgement's colour. A tap calls [onRecent] with the game and the ply.
 */
@Composable
private fun RecentBox(list: RecentList, onRecent: (Int, Int) -> Unit) {
    val shape = RoundedCornerShape(8.dp)
    Card {
        Text(list.title, fontSize = 15.sp, fontWeight = FontWeight.Bold, color = TextColor)
        Text(list.text, fontSize = 13.sp, color = Text2Color)
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            list.rows.forEach { row ->
                Column(
                    Modifier
                        .fillMaxWidth()
                        .clip(shape)
                        .background(Surface2Color)
                        .clickable(role = Role.Button, onClick = { onRecent(row.gameId, row.ply) })
                        .padding(horizontal = 12.dp, vertical = 10.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    Text(row.title, fontSize = 13.sp, color = Text2Color)
                    Text(row.line, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = hexColor(row.color))
                }
            }
        }
    }
}

/** A colour from the core's "#rrggbb" word, or [fallback] when the word is not a colour. */
internal fun hexColor(hex: String, fallback: Color = TextColor): Color =
    runCatching { Color(android.graphics.Color.parseColor(hex)) }.getOrDefault(fallback)
