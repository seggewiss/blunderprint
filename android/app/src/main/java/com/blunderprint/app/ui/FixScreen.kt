package com.blunderprint.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.Board
import com.blunderprint.app.Choice
import com.blunderprint.app.FixView
import com.caverock.androidsvg.SVG
import kotlin.math.roundToInt

/** The glyph of each palette piece: the outlined ones for White (upper case), the solid ones for Black. */
private val pieceGlyphs = mapOf(
    "K" to "♔", "Q" to "♕", "R" to "♖", "B" to "♗", "N" to "♘", "P" to "♙",
    "k" to "♚", "q" to "♛", "r" to "♜", "b" to "♝", "n" to "♞", "p" to "♟",
)

/**
 * One diagram to check. It shows its title and sub-line, its board (the square to check is marked in the picture), the
 * words about that square and what to do, the palette of the pieces and an empty square, whose move it is, the
 * problem when the diagram can't be right, and the buttons: leave it out, and the next step ([FixView.next]).
 *
 * A tap on a square is [onSquare] with its name; a palette piece is [onPiece] with its id; the turn is [onTurn] with
 * "white" or "black". [onBack] goes back to the page. [view] is null while it loads.
 */
@Composable
fun FixScreen(
    view: FixView?,
    onBack: () -> Unit,
    onSquare: (String) -> Unit,
    onPiece: (String) -> Unit,
    onTurn: (String) -> Unit,
    onLeave: () -> Unit,
    onNext: () -> Unit,
) {
    Column(Modifier.fillMaxSize().safeDrawingPadding()) {
        BackBar(title = view?.title.orEmpty(), backLabel = "Back to the page", onBack = onBack)
        Column(
            Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(start = 16.dp, end = 16.dp, bottom = 16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            if (view == null) {
                Box(Modifier.fillMaxWidth().padding(top = 48.dp), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(color = ProgressColor)
                }
            } else {
                view.failure?.let { failure ->
                    Text(failure.text, fontSize = 14.sp, color = CriticalTextColor)
                }
                if (view.sub.isNotEmpty()) {
                    Text(view.sub, fontSize = 13.sp, color = Text2Color)
                }
                view.board?.let { board ->
                    SquareBoard(board = board, onSquare = onSquare)
                }
                if (view.text.isNotEmpty()) {
                    Text(view.text, fontSize = 15.sp, color = TextColor)
                }
                if (view.ask.isNotEmpty()) {
                    Text(view.ask, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = TextColor)
                }
                Palette(pieces = view.pieces, onPiece = onPiece)
                if (view.turns.isNotEmpty()) {
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        view.turns.forEach { turn ->
                            Segment(
                                label = turn.label,
                                selected = view.turn == turn.id,
                                onClick = { onTurn(turn.id) },
                                modifier = Modifier.weight(1f),
                            )
                        }
                    }
                }
                view.problem?.let { problem ->
                    Card {
                        Text(problem.title, fontSize = 15.sp, fontWeight = FontWeight.Bold, color = TextColor)
                        Text(problem.text, fontSize = 13.sp, color = Text2Color)
                    }
                }
                if (view.leave.isNotEmpty()) {
                    SecondaryButton(text = view.leave, onClick = onLeave)
                }
                view.next?.let { next ->
                    PrimaryButton(text = next.label, onClick = onNext)
                }
            }
        }
    }
}

/**
 * A board to tap squares of (a diagram to check, What's hanging?): its picture, and a tap on any square is [onSquare]
 * with the square's name, such as "e5". The board is square and fills its width.
 */
@Composable
internal fun SquareBoard(board: Board, onSquare: (String) -> Unit) {
    val picture = remember(board.svg) { runCatching { SVG.getFromString(board.svg) }.getOrNull() }
    var widthPx by remember { mutableFloatStateOf(0f) }
    val latestSquare by rememberUpdatedState(onSquare)
    Box(
        Modifier
            .fillMaxWidth()
            .aspectRatio(1f)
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
            .pointerInput(board.flip) {
                detectTapGestures { offset ->
                    squareUnder(offset, widthPx, board.flip)?.let { latestSquare(it) }
                }
            },
    ) { }
}

/** The palette: the pieces and the empty square, seven to a row. A tap is [onPiece] with the piece's id. */
@Composable
private fun Palette(pieces: List<Choice>, onPiece: (String) -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        pieces.chunked(7).forEach { row ->
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                row.forEach { piece ->
                    PieceCell(piece = piece, onClick = { onPiece(piece.id) }, modifier = Modifier.weight(1f))
                }
                repeat(7 - row.size) { Spacer(Modifier.weight(1f)) }
            }
        }
    }
}

/** One piece of the palette: its glyph, and its label under it (the label is the accessible name too). */
@Composable
private fun PieceCell(piece: Choice, onClick: () -> Unit, modifier: Modifier) {
    val shape = RoundedCornerShape(8.dp)
    Column(
        modifier
            .defaultMinSize(minHeight = 64.dp)
            .clip(shape)
            .background(Surface2Color, shape)
            .border(1.dp, BorderColor, shape)
            .clickable(role = Role.Button, onClick = onClick)
            .padding(horizontal = 2.dp, vertical = 6.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(2.dp),
    ) {
        Text(pieceGlyphs[piece.id].orEmpty(), fontSize = 28.sp, color = TextColor)
        Text(piece.label, fontSize = 11.sp, color = Text2Color, textAlign = TextAlign.Center)
    }
}

/** The square under [position] on a board [size] pixels wide, with the board turned if [flip]; null outside the board. */
private fun squareUnder(position: Offset, size: Float, flip: Boolean): String? {
    if (size <= 0f || position.x < 0f || position.y < 0f || position.x >= size || position.y >= size) return null
    val cell = size / 8f
    val col = (position.x / cell).toInt().coerceIn(0, 7)
    val row = (position.y / cell).toInt().coerceIn(0, 7)
    val file = if (flip) 7 - col else col
    val rank = if (flip) row else 7 - row
    return "${'a' + file}${'1' + rank}"
}
