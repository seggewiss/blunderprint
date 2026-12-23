package com.blunderprint.app.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.changedToUp
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.GameCategories
import com.blunderprint.app.GameMenuItem
import com.blunderprint.app.GameMistake
import com.blunderprint.app.GameMove
import com.blunderprint.app.GameView
import com.blunderprint.app.Graph
import com.blunderprint.app.MoveRow
import com.blunderprint.app.R
import kotlinx.coroutines.delay
import kotlin.math.roundToInt

/**
 * One game. The top bar has back and the overflow menu ([GameView.menu]; [onMenu] gets its id). Under it: the header,
 * the board (it doesn't take moves), the step row, the evaluation graph, the detail words, and the tabs Moves, Good,
 * Mistakes and Notes ([GameView.tab] is the one it opens on). A tap on a good move or a mistake calls [onFocus], which
 * shows the position before it with its arrows. [view] is null while the game loads. [progress] is the analysis's words while it runs, or
 * null. [categories] is the category sheet of a mistake, loaded by [onOpenCategories]. [saved] is the core's "Saved".
 * [backLabel] names where the back arrow goes, for screen readers.
 */
@Composable
fun GameScreen(
    view: GameView?,
    progress: String?,
    categories: GameCategories?,
    saved: String,
    onBack: () -> Unit,
    onMenu: (String) -> Unit,
    onStep: (String) -> Unit,
    onGoto: (Int) -> Unit,
    onFocus: (Int) -> Unit,
    onAnalyse: () -> Unit,
    onHideEngine: (Boolean) -> Unit,
    onOpenCategories: (Int) -> Unit,
    onCategory: (Int, String) -> Unit,
    onNotes: (String) -> Unit,
    error: String? = null,
    backLabel: String = "Back to Games",
) {
    Column(Modifier.fillMaxSize().safeDrawingPadding()) {
        GameTop(
            title = view?.title.orEmpty(),
            menu = view?.menu.orEmpty(),
            backLabel = backLabel,
            onBack = onBack,
            onMenu = onMenu,
        )
        if (view == null) {
            Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
                CircularProgressIndicator(color = ProgressColor)
            }
        } else {
            Column(
                Modifier
                    .weight(1f)
                    .verticalScroll(rememberScrollState())
                    .padding(start = 16.dp, end = 16.dp, bottom = 16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                GameContent(
                    view = view,
                    progress = progress,
                    error = error,
                    categories = categories,
                    saved = saved,
                    onStep = onStep,
                    onGoto = onGoto,
                    onFocus = onFocus,
                    onAnalyse = onAnalyse,
                    onHideEngine = onHideEngine,
                    onOpenCategories = onOpenCategories,
                    onCategory = onCategory,
                    onNotes = onNotes,
                )
            }
        }
    }
}

/** The top bar: the back arrow, the game's title and the overflow menu when there is one. */
@Composable
private fun GameTop(
    title: String,
    menu: List<GameMenuItem>,
    backLabel: String,
    onBack: () -> Unit,
    onMenu: (String) -> Unit,
) {
    var open by remember { mutableStateOf(false) }
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        IconButton(onClick = onBack, modifier = Modifier.size(44.dp)) {
            Icon(painter = painterResource(R.drawable.ic_back), contentDescription = backLabel, tint = TextColor)
        }
        Text(
            title,
            fontSize = 17.sp,
            fontWeight = FontWeight.Bold,
            color = TextColor,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.weight(1f).padding(start = 4.dp),
        )
        if (menu.isNotEmpty()) {
            Box {
                IconButton(onClick = { open = true }, modifier = Modifier.size(44.dp)) {
                    Icon(painter = painterResource(R.drawable.ic_more), contentDescription = "Menu", tint = TextColor)
                }
                DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
                    menu.forEach { item ->
                        DropdownMenuItem(
                            text = { Text(item.label, fontSize = 15.sp) },
                            onClick = {
                                open = false
                                onMenu(item.id)
                            },
                        )
                    }
                }
            }
        }
    }
}

/** The game's body: header, board, steps, graph, detail, tabs. The notes are saved 700 ms after the last change. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ColumnScope.GameContent(
    view: GameView,
    progress: String?,
    error: String?,
    categories: GameCategories?,
    saved: String,
    onStep: (String) -> Unit,
    onGoto: (Int) -> Unit,
    onFocus: (Int) -> Unit,
    onAnalyse: () -> Unit,
    onHideEngine: (Boolean) -> Unit,
    onOpenCategories: (Int) -> Unit,
    onCategory: (Int, String) -> Unit,
    onNotes: (String) -> Unit,
) {
    var tab by remember(view.id) { mutableStateOf(view.tab) }
    var text by remember(view.id) { mutableStateOf(view.notes) }
    var dirty by remember(view.id) { mutableStateOf(false) }
    var choosingPly by remember(view.id) { mutableStateOf<Int?>(null) }
    val latestText by rememberUpdatedState(text)
    val latestDirty by rememberUpdatedState(dirty)
    val latestNotes by rememberUpdatedState(onNotes)

    LaunchedEffect(text) {
        if (!dirty) return@LaunchedEffect
        delay(700)
        latestNotes(text)
        dirty = false
    }
    // Leaving the game saves a note that is still waiting its pause.
    DisposableEffect(view.id) {
        onDispose {
            if (latestDirty) latestNotes(latestText)
        }
    }

    Text(view.header, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
    Text(subText(view.sub, view.subGood), fontSize = 13.sp, color = Text2Color)
    view.board?.let { board ->
        ChessBoard(board = board, onMove = {}, interactive = false)
    }

    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        StepIcon(icon = R.drawable.ic_first, label = "Start") { onStep("start") }
        StepIcon(icon = R.drawable.ic_chevron_left, label = "Back one move") { onStep("back") }
        StepIcon(icon = R.drawable.ic_chevron_right, label = "Forward one move") { onStep("forward") }
        StepIcon(icon = R.drawable.ic_last, label = "End") { onStep("end") }
        Text(
            view.label,
            fontSize = 16.sp,
            fontWeight = FontWeight.Bold,
            color = styleColor(view.labelStyle) ?: TextColor,
            modifier = Modifier.weight(1f).padding(start = 8.dp),
        )
    }

    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text(
            "Hide engine (analyse it yourself first)",
            fontSize = 15.sp,
            color = TextColor,
            modifier = Modifier.weight(1f),
        )
        Switch(checked = view.hideEngine, onCheckedChange = onHideEngine)
    }

    if (view.hideEngine) {
        HiddenGraph(text = view.hiddenText)
    } else {
        view.graph?.let { graph ->
            EvalGraph(graph = graph, ply = view.shown, onPly = onGoto)
        }
    }
    if (!view.hideEngine && view.detail.isNotEmpty()) {
        Text(spansText(view.detail), fontSize = 14.sp, color = TextColor)
    }
    if (progress != null) {
        Text(progress, fontSize = 14.sp, color = Text2Color)
    } else {
        if (error != null) Text(error, fontSize = 14.sp, color = CriticalTextColor)
        if (!view.analysed) PrimaryButton(text = "Analyse now", onClick = onAnalyse)
    }

    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        view.tabs.forEach { item ->
            Segment(
                label = item.label,
                selected = tab == item.id,
                onClick = {
                    // The Good and the Mistakes tab show their first move on the board.
                    val first = when (item.id) {
                        "good" -> view.good.firstOrNull()?.ply
                        "mistakes" -> view.mistakes.firstOrNull()?.ply
                        else -> null
                    }
                    if (tab != item.id && first != null) onFocus(first)
                    tab = item.id
                },
                modifier = Modifier.weight(1f),
            )
        }
    }
    when (tab) {
        "moves" -> MovesList(moves = view.moves, ply = view.shown, onGoto = onGoto)
        "good" -> GoodList(view = view, onFocus = onFocus)
        "mistakes" -> MistakesList(
            mistakes = view.mistakes,
            empty = view.mistakesEmpty,
            onGoto = onFocus,
            onPickCategory = { ply ->
                choosingPly = ply
                onOpenCategories(ply)
            },
        )
        else -> {
            Text(view.notesHint, fontSize = 13.sp, color = Text2Color)
            OutlinedTextField(
                value = text,
                onValueChange = {
                    text = it
                    dirty = true
                },
                modifier = Modifier.fillMaxWidth(),
                minLines = 6,
                colors = fieldColors(),
            )
            if (saved.isNotEmpty() && !dirty) {
                Text(saved, fontSize = 13.sp, color = Text2Color)
            }
        }
    }

    val chosen = choosingPly
    if (chosen != null && categories != null) {
        ModalBottomSheet(onDismissRequest = { choosingPly = null }, containerColor = SurfaceColor) {
            Column(Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, bottom = 20.dp)) {
                Text(
                    categories.title,
                    fontSize = 15.sp,
                    fontWeight = FontWeight.Bold,
                    color = TextColor,
                    modifier = Modifier.padding(bottom = 4.dp),
                )
                categories.options.forEach { option ->
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .defaultMinSize(minHeight = 48.dp)
                            .clickable(
                                role = Role.Button,
                                onClick = {
                                    choosingPly = null
                                    onCategory(chosen, option.id)
                                },
                            ),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            option.label,
                            fontSize = 15.sp,
                            fontWeight = if (option.selected) FontWeight.SemiBold else FontWeight.Normal,
                            color = if (option.selected) AccentTextColor else TextColor,
                        )
                    }
                }
            }
        }
    }
}

/** The line under the header, with its [good] part ("4 good moves") in green. */
private fun subText(sub: String, good: String): AnnotatedString = buildAnnotatedString {
    append(sub)
    val start = if (good.isEmpty()) -1 else sub.indexOf(good)
    if (start >= 0) addStyle(SpanStyle(color = GoodTextColor), start, start + good.length)
}

/**
 * Your good moves: each row is the move, what it does and its kind as a pill; a tap shows it on the board. Under them
 * what was good about the whole game. With neither, the core's words.
 */
@Composable
private fun GoodList(view: GameView, onFocus: (Int) -> Unit) {
    if (view.goodEmpty.isNotEmpty()) Text(view.goodEmpty, fontSize = 14.sp, color = Text2Color)
    val shape = RoundedCornerShape(8.dp)
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        view.good.forEach { move ->
            Row(
                Modifier
                    .fillMaxWidth()
                    .clip(shape)
                    .background(Surface2Color, shape)
                    .clickable(role = Role.Button, onClick = { onFocus(move.ply) })
                    .padding(horizontal = 12.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    Text(move.move, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = GoodTextColor)
                    Text(move.line, fontSize = 13.sp, color = Text2Color)
                }
                Pill(move.kind, good = true)
            }
        }
        if (view.facts.isNotEmpty()) SectionLabel(view.factsTitle)
        view.facts.forEach { fact ->
            Column(
                Modifier
                    .fillMaxWidth()
                    .clip(shape)
                    .background(Surface2Color, shape)
                    .padding(horizontal = 12.dp, vertical = 10.dp),
                verticalArrangement = Arrangement.spacedBy(3.dp),
            ) {
                Text(fact.title, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = TextColor)
                Text(fact.line, fontSize = 13.sp, color = Text2Color)
            }
        }
    }
}

/** A step button of the step row: 44 dp, with its description for screen readers. */
@Composable
private fun StepIcon(icon: Int, label: String, onClick: () -> Unit) {
    IconButton(onClick = onClick, modifier = Modifier.size(44.dp)) {
        Icon(painter = painterResource(icon), contentDescription = label, tint = TextColor)
    }
}

/** The place of the graph while the engine is hidden: the words of the core. */
@Composable
private fun HiddenGraph(text: String) {
    val shape = RoundedCornerShape(8.dp)
    Box(
        Modifier
            .fillMaxWidth()
            .height(120.dp)
            .clip(shape)
            .background(SurfaceColor, shape)
            .border(1.dp, LineColor, shape)
            .padding(12.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(text, fontSize = 14.sp, color = Text2Color)
    }
}

/**
 * The evaluation graph: White's win % per ply, from the middle line at the start. The judgement marks are dots in
 * their colours and the current ply a line. A tap or a drag jumps to the ply under the finger ([onPly]).
 */
@Composable
private fun EvalGraph(graph: Graph, ply: Int, onPly: (Int) -> Unit) {
    val plies = graph.points.size
    val series = listOf(50f) + graph.points
    var widthPx by remember { mutableFloatStateOf(0f) }
    val latestOnPly by rememberUpdatedState(onPly)
    val shape = RoundedCornerShape(8.dp)
    Canvas(
        Modifier
            .fillMaxWidth()
            .height(120.dp)
            .clip(shape)
            .background(SurfaceColor, shape)
            .border(1.dp, LineColor, shape)
            .onSizeChanged { widthPx = it.width.toFloat() }
            .pointerInput(plies) {
                if (plies == 0) return@pointerInput
                awaitEachGesture {
                    val down = awaitFirstDown()
                    var sent = -1
                    fun send(x: Float) {
                        val target = plyAt(x, widthPx, plies)
                        if (target != sent) {
                            sent = target
                            latestOnPly(target)
                        }
                    }
                    send(down.position.x)
                    while (true) {
                        val change = awaitPointerEvent().changes.first()
                        if (change.changedToUp()) break
                        send(change.position.x)
                    }
                }
            },
    ) {
        val w = size.width
        val h = size.height
        val n = plies.coerceAtLeast(1)
        val mid = h / 2f
        fun xOf(k: Int): Float = w * k / n
        fun yOf(v: Float): Float = h * (1f - v.coerceIn(0f, 100f) / 100f)

        drawLine(BorderColor, Offset(0f, mid), Offset(w, mid), strokeWidth = 1.dp.toPx())
        if (plies > 0) {
            val area = Path().apply {
                moveTo(0f, mid)
                series.forEachIndexed { k, v -> lineTo(xOf(k), yOf(v)) }
                lineTo(w, mid)
                close()
            }
            drawPath(area, TextColor.copy(alpha = 0.18f))
            val line = Path().apply {
                series.forEachIndexed { k, v ->
                    if (k == 0) moveTo(xOf(0), yOf(v)) else lineTo(xOf(k), yOf(v))
                }
            }
            drawPath(line, TextColor, style = Stroke(width = 2.dp.toPx()))
            graph.marks.forEach { mark ->
                val v = series.getOrNull(mark.ply) ?: return@forEach
                drawCircle(
                    color = styleColor(mark.style) ?: TextColor,
                    radius = 4.dp.toPx(),
                    center = Offset(xOf(mark.ply), yOf(v)),
                )
            }
            val playhead = xOf(ply.coerceIn(0, n))
            drawLine(AccentTextColor, Offset(playhead, 0f), Offset(playhead, h), strokeWidth = 2.dp.toPx())
        }
    }
}

/** The ply under x on a graph [width] pixels wide with [plies] plies (0 is the start). */
private fun plyAt(x: Float, width: Float, plies: Int): Int =
    if (width <= 0f || plies <= 0) 0 else (x / width * plies).roundToInt().coerceIn(0, plies)

/** The move list in two columns: the move number, White's move and Black's. The current ply is highlighted. */
@Composable
private fun MovesList(moves: List<MoveRow>, ply: Int, onGoto: (Int) -> Unit) {
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(2.dp)) {
        moves.forEach { row ->
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text("${row.no}.", fontSize = 14.sp, color = Text2Color, modifier = Modifier.width(40.dp))
                MoveCell(move = row.white, current = ply, onGoto = onGoto, modifier = Modifier.weight(1f))
                MoveCell(move = row.black, current = ply, onGoto = onGoto, modifier = Modifier.weight(1f))
            }
        }
    }
}

/** One move of the list: its SAN and judgement mark in the mark's colour; a tap goes to it. */
@Composable
private fun MoveCell(move: GameMove?, current: Int, onGoto: (Int) -> Unit, modifier: Modifier) {
    if (move == null) {
        Box(modifier) {}
        return
    }
    val selected = move.ply == current
    val shape = RoundedCornerShape(6.dp)
    Box(
        modifier
            .defaultMinSize(minHeight = 44.dp)
            .clip(shape)
            .background(if (selected) AccentChipColor else Color.Transparent, shape)
            .clickable(role = Role.Button, onClick = { onGoto(move.ply) })
            .padding(horizontal = 8.dp),
        contentAlignment = Alignment.CenterStart,
    ) {
        Text(
            "${move.san}${move.mark}",
            fontSize = 15.sp,
            fontWeight = if (selected) FontWeight.Bold else FontWeight.Normal,
            color = styleColor(move.style) ?: TextColor,
        )
    }
}

/**
 * Your mistakes: each row is the move and its mark, the better move, and the category pill. A tap on the row goes to
 * the move; a tap on the pill opens the category sheet ([onPickCategory] with the ply).
 */
@Composable
private fun MistakesList(
    mistakes: List<GameMistake>,
    empty: String,
    onGoto: (Int) -> Unit,
    onPickCategory: (Int) -> Unit,
) {
    if (mistakes.isEmpty()) {
        Text(empty, fontSize = 14.sp, color = Text2Color)
        return
    }
    val shape = RoundedCornerShape(8.dp)
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        mistakes.forEach { mistake ->
            Row(
                Modifier
                    .fillMaxWidth()
                    .clip(shape)
                    .background(Surface2Color, shape)
                    .clickable(role = Role.Button, onClick = { onGoto(mistake.ply) })
                    .padding(horizontal = 12.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    Text(
                        "${mistake.move} ${mistake.mark}",
                        fontSize = 15.sp,
                        fontWeight = FontWeight.SemiBold,
                        color = styleColor(mistake.style) ?: TextColor,
                    )
                    if (mistake.better.isNotEmpty()) {
                        Text("Better was ${mistake.better}", fontSize = 13.sp, color = Text2Color)
                    }
                }
                if (mistake.category.isNotEmpty()) {
                    Box(
                        Modifier
                            .defaultMinSize(minWidth = 44.dp, minHeight = 44.dp)
                            .clickable(role = Role.Button, onClick = { onPickCategory(mistake.ply) }),
                        contentAlignment = Alignment.Center,
                    ) {
                        Pill(mistake.category)
                    }
                }
            }
        }
    }
}
