package com.blunderprint.app.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.input.pointer.changedToUp
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalViewConfiguration
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.Board
import com.caverock.androidsvg.SVG
import kotlin.math.roundToInt

/** The square of a selected piece: #338ced90 (the design's selection colour). */
private val SelectedFill = Color(0x90338CED)

/** The squares a selected piece may go to: #338ced45. */
private val TargetFill = Color(0x45338CED)

/**
 * The board of a phone screen, from the core's picture. Tap a piece and then its square, or drag it there.
 * The selection and the targets are drawn over the picture. The board is square and fills its width.
 *
 * A move is [onMove] with its UCI text, e.g. "e7e8q". When a pawn can promote in several ways, a dialog asks
 * (Queen, Rook, Bishop, Knight), unless [Board.promotion] is "queen", which picks the queen. Without legal moves,
 * or with [interactive] false, the board only shows.
 */
@Composable
fun ChessBoard(
    board: Board,
    onMove: (String) -> Unit,
    modifier: Modifier = Modifier,
    interactive: Boolean = true,
) {
    val picture = remember(board.svg) { runCatching { SVG.getFromString(board.svg) }.getOrNull() }
    var selected by remember(board) { mutableStateOf<String?>(null) }
    var choices by remember(board) { mutableStateOf<List<String>>(emptyList()) }
    var widthPx by remember { mutableFloatStateOf(0f) }
    val slop = LocalViewConfiguration.current.touchSlop
    val playable = interactive && board.legal.isNotEmpty()
    val currentMove by rememberUpdatedState(onMove)

    // One legal move goes at once; several promotions ask, or pick the queen when the setting says so.
    fun pick(moves: List<String>) {
        when {
            moves.size == 1 -> currentMove(moves[0])
            board.promotion == "ask" -> choices = moves
            else -> currentMove(moves.firstOrNull { it.endsWith("q") } ?: moves[0])
        }
    }

    Box(
        modifier = modifier
            .fillMaxWidth()
            .aspectRatio(1f)
            .semantics { contentDescription = "Chess board" }
            .drawWithCache {
                val drawn = if (picture != null && size.width >= 1f && size.height >= 1f) {
                    picture.renderToPicture(size.width.roundToInt(), size.height.roundToInt())
                } else {
                    null
                }
                onDrawBehind {
                    if (drawn != null) drawContext.canvas.nativeCanvas.drawPicture(drawn)
                }
            }
            .onSizeChanged { widthPx = it.width.toFloat() }
            .pointerInput(board, playable) {
                if (!playable) return@pointerInput
                awaitEachGesture {
                    val down = awaitFirstDown()
                    val from = squareAt(down.position, widthPx, board.flip)
                    val before = selected
                    if (from != null && hasMoves(board, from)) selected = from
                    var dragged = false
                    var upPosition = down.position
                    while (true) {
                        val change = awaitPointerEvent().changes.first()
                        if (change.changedToUp()) {
                            upPosition = change.position
                            break
                        }
                        if ((change.position - down.position).getDistance() > slop) dragged = true
                    }
                    val to = squareAt(upPosition, widthPx, board.flip)
                    if (dragged) {
                        if (from != null && to != null && to != from) {
                            val moves = board.legal.filter { it.startsWith(from + to) }
                            if (moves.isNotEmpty()) {
                                selected = null
                                pick(moves)
                            }
                        }
                    } else if (to != null) {
                        val target: List<String> = if (before == null) emptyList() else
                            board.legal.filter { it.startsWith(before) && it.substring(2, 4) == to }
                        when {
                            target.isNotEmpty() -> {
                                selected = null
                                pick(target)
                            }
                            hasMoves(board, to) -> selected = to
                            else -> selected = null
                        }
                    }
                }
            },
    ) {
        if (playable) {
            Canvas(Modifier.fillMaxSize()) {
                val cell = size.width / 8f
                val chosen = selected
                if (chosen != null) {
                    drawRect(SelectedFill, squareOffset(chosen, cell, board.flip), Size(cell, cell))
                    board.legal.filter { it.startsWith(chosen) }.map { it.substring(2, 4) }.distinct().forEach { to ->
                        drawRect(TargetFill, squareOffset(to, cell, board.flip), Size(cell, cell))
                    }
                }
            }
        }
    }

    if (choices.isNotEmpty()) {
        AlertDialog(
            onDismissRequest = { choices = emptyList() },
            containerColor = SurfaceColor,
            titleContentColor = TextColor,
            title = { Text("Promote to", fontWeight = FontWeight.Bold) },
            text = {
                Column {
                    choices.forEach { uci ->
                        TextButton(
                            onClick = {
                                choices = emptyList()
                                currentMove(uci)
                            },
                        ) {
                            Text(promotionName(uci), fontSize = 16.sp, color = TextColor)
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = { choices = emptyList() }) {
                    Text("Cancel", color = TextColor)
                }
            },
        )
    }
}

/** The square under [position] on a board [size] pixels wide, or null outside the board. */
private fun squareAt(position: Offset, size: Float, flip: Boolean): String? {
    if (size <= 0f || position.x < 0f || position.y < 0f || position.x >= size || position.y >= size) return null
    val cell = size / 8f
    val col = (position.x / cell).toInt().coerceIn(0, 7)
    val row = (position.y / cell).toInt().coerceIn(0, 7)
    val file = if (flip) 7 - col else col
    val rank = if (flip) row else 7 - row
    return "${'a' + file}${'1' + rank}"
}

/** The top-left corner of the square [name] (like "e4") on the board, with the board turned if [flip]. */
private fun squareOffset(name: String, cell: Float, flip: Boolean): Offset {
    val file = name[0] - 'a'
    val rank = name[1] - '1'
    val col = if (flip) 7 - file else file
    val row = if (flip) rank else 7 - rank
    return Offset(col * cell, row * cell)
}

/** Whether the piece on [square] may move. */
private fun hasMoves(board: Board, square: String): Boolean = board.legal.any { it.startsWith(square) }

/** The name of the piece a promotion UCI ends with. */
private fun promotionName(uci: String): String = when (uci.lastOrNull()) {
    'q' -> "Queen"
    'r' -> "Rook"
    'b' -> "Bishop"
    'n' -> "Knight"
    else -> "Queen"
}
