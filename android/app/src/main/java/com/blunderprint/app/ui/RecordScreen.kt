package com.blunderprint.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.NoBoard
import com.blunderprint.app.RecordEndView
import com.blunderprint.app.RecordSavedView
import com.blunderprint.app.RecordStartView
import com.blunderprint.app.RecordView

/**
 * Train › Play › Record a game, a game over the board on the Pegasus. The screen shows one of four things, in this
 * order: the saved card ([saved]), the game being recorded ([view], with the board in your colour at the bottom, the
 * moves, the status and the buttons by id "takeback" and "end"), the start ([start]: the side, the opponent, the wait
 * for the start position and Start recording), or the no-board card. [end] opens the result dialog over it.
 *
 * [start] is null while it loads. [boardLine] is the Pegasus's line, shown once a board was connected. Moves from the
 * board and taps go to [onMove]. The saved card's "open" button goes to [onOpenGame] with the game's id, and its other
 * button (by id) to [onBackToTrain].
 */
@Composable
fun RecordScreen(
    start: RecordStartView?,
    view: RecordView?,
    end: RecordEndView?,
    saved: RecordSavedView?,
    boardLine: String?,
    onBack: () -> Unit,
    onSide: (String) -> Unit,
    onOpponent: (String) -> Unit,
    onStart: () -> Unit,
    onMove: (String) -> Unit,
    onTakeBack: () -> Unit,
    onEnd: () -> Unit,
    onSave: (String) -> Unit,
    onKeep: () -> Unit,
    onOpenGame: (Int) -> Unit,
    onBackToTrain: () -> Unit,
    onConnect: () -> Unit,
    onBoardLine: () -> Unit,
) {
    Column(Modifier.fillMaxSize().safeDrawingPadding()) {
        BackBar(title = start?.title.orEmpty(), backLabel = "Back to Train", onBack = onBack)
        if (start == null) {
            Box(Modifier.fillMaxWidth().padding(top = 48.dp), contentAlignment = Alignment.Center) {
                CircularProgressIndicator(color = ProgressColor)
            }
        } else {
            Column(
                Modifier
                    .weight(1f)
                    .verticalScroll(rememberScrollState())
                    .padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                boardLine?.let { PegasusLine(line = it, onClick = onBoardLine) }
                val current = view
                val noBoard = start.noBoard
                when {
                    saved != null -> SavedCard(saved = saved, onOpenGame = onOpenGame, onBackToTrain = onBackToTrain)
                    current != null -> RecordingBody(
                        view = current,
                        onMove = onMove,
                        onTakeBack = onTakeBack,
                        onEnd = onEnd,
                    )
                    noBoard != null -> NoBoardBody(noBoard = noBoard, onConnect = onConnect, onBack = onBack)
                    else -> StartBody(start = start, onSide = onSide, onOpponent = onOpponent, onStart = onStart)
                }
                end?.let { result -> EndDialog(end = result, onSave = onSave, onKeep = onKeep) }
            }
        }
    }
}

/** The start: the side, the opponent (optional), the wait for the start position, and Start recording. */
@Composable
private fun StartBody(
    start: RecordStartView,
    onSide: (String) -> Unit,
    onOpponent: (String) -> Unit,
    onStart: () -> Unit,
) {
    Text("You play", fontSize = 13.sp, color = Text2Color)
    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        start.sides.forEach { side ->
            Segment(
                label = side.label,
                selected = start.side == side.id,
                onClick = { onSide(side.id) },
                modifier = Modifier.weight(1f),
            )
        }
    }
    var opponent by remember(start.opponent) { mutableStateOf(start.opponent) }
    OutlinedTextField(
        value = opponent,
        onValueChange = {
            opponent = it
            onOpponent(it)
        },
        label = { Text("Opponent") },
        singleLine = true,
        modifier = Modifier.fillMaxWidth(),
    )
    if (start.waiting.isNotEmpty()) {
        Text(start.waiting, fontSize = 14.sp, color = Text2Color)
    }
    PrimaryButton(text = start.start.label, enabled = start.start.enabled, onClick = onStart)
}

/** The game being recorded: the board, the moves, the status, any problem, and the buttons by id. */
@Composable
private fun RecordingBody(
    view: RecordView,
    onMove: (String) -> Unit,
    onTakeBack: () -> Unit,
    onEnd: () -> Unit,
) {
    view.board?.let { board -> ChessBoard(board = board, onMove = onMove) }
    if (view.status.isNotEmpty()) {
        Text(view.status, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
    }
    view.problem?.let { problem -> Text(problem.text, fontSize = 14.sp, color = CriticalTextColor) }
    if (view.moves.isNotEmpty()) {
        Card {
            Text(view.moves.joinToString(" "), fontSize = 14.sp, color = TextColor)
        }
    }
    view.buttons.forEach { button ->
        SecondaryButton(
            text = button.label,
            enabled = button.enabled,
            onClick = {
                when (button.id) {
                    "takeback" -> onTakeBack()
                    "end" -> onEnd()
                    else -> Unit
                }
            },
        )
    }
}

/** The no-board card: its words, with "connect" as the main action; the other button leaves for the Play screen. */
@Composable
private fun NoBoardBody(noBoard: NoBoard, onConnect: () -> Unit, onBack: () -> Unit) {
    Card {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(noBoard.title, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
            if (noBoard.text.isNotEmpty()) Text(noBoard.text, fontSize = 14.sp, color = Text2Color)
            noBoard.buttons.forEach { button ->
                if (button.id == "connect") {
                    PrimaryButton(text = button.label, onClick = onConnect)
                } else {
                    SecondaryButton(text = button.label, onClick = onBack)
                }
            }
        }
    }
}

/** The dialog of the end: the result choices (one is picked), then Save the game or Keep recording. */
@Composable
private fun EndDialog(end: RecordEndView, onSave: (String) -> Unit, onKeep: () -> Unit) {
    var result by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onKeep,
        containerColor = SurfaceColor,
        titleContentColor = TextColor,
        title = { Text(end.title, fontWeight = FontWeight.Bold) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                end.results.forEach { choice ->
                    Segment(
                        label = choice.label,
                        selected = result == choice.id,
                        onClick = { result = choice.id },
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }
        },
        confirmButton = {
            TextButton(onClick = { onSave(result) }, enabled = result.isNotEmpty()) {
                Text(end.save, color = TextColor)
            }
        },
        dismissButton = {
            TextButton(onClick = onKeep) {
                Text(end.keep, color = TextColor)
            }
        },
    )
}

/**
 * The saved card: its words, and its buttons by id ("open" opens the game in Games, "train" goes back to Train). A
 * failed save shows its problem above the card's words.
 */
@Composable
private fun SavedCard(saved: RecordSavedView, onOpenGame: (Int) -> Unit, onBackToTrain: () -> Unit) {
    Card {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(saved.title, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
            Text(saved.text, fontSize = 14.sp, color = Text2Color)
            saved.problem?.let { problem -> Text(problem.text, fontSize = 14.sp, color = CriticalTextColor) }
        }
    }
    saved.buttons.forEach { button ->
        if (button.id == "open") {
            saved.gameId?.let { id -> PrimaryButton(text = button.label, onClick = { onOpenGame(id) }) }
        } else {
            SecondaryButton(text = button.label, onClick = onBackToTrain)
        }
    }
}
