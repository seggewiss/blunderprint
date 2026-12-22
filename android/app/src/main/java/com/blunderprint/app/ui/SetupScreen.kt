package com.blunderprint.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.Choice
import com.blunderprint.app.NoBoard
import com.blunderprint.app.Notice
import com.blunderprint.app.SetupView

/**
 * Setting up an exercise's position on the Pegasus, with the board's lights. The core's words are shown as they come:
 * the steps with their ticks, the current step, the box of a square that must stay empty, the note, and the done card
 * when the position stands (the caller then opens the exercise). [view] is null while it loads.
 *
 * The buttons go by their id to [onButton]: "all" lights every target square, "screen" solves on the screen, and
 * "connect" connects the board (on the no-board card). [boardLine] is the Pegasus's line, shown once a board was connected.
 */
@Composable
fun SetupScreen(
    view: SetupView?,
    boardLine: String?,
    onBack: () -> Unit,
    onButton: (String) -> Unit,
    onBoardLine: () -> Unit,
) {
    Column(Modifier.fillMaxSize().safeDrawingPadding()) {
        BackBar(title = view?.title.orEmpty(), backLabel = "Back to the exercise", onBack = onBack)
        if (view == null) {
            Box(Modifier.fillMaxWidth().padding(top = 48.dp), contentAlignment = Alignment.Center) {
                CircularProgressIndicator(color = ProgressColor)
            }
        } else {
            boardLine?.let { PegasusLine(line = it, onClick = onBoardLine) }
            Column(
                Modifier
                    .weight(1f)
                    .verticalScroll(rememberScrollState())
                    .padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                if (view.sub.isNotEmpty()) {
                    Text(view.sub, fontSize = 13.sp, color = Text2Color)
                }
                val noBoard = view.noBoard
                if (noBoard != null) {
                    NoBoardCard(noBoard = noBoard, onButton = onButton)
                } else {
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        view.steps.forEach { step -> StepLine(text = step.text, done = step.done, current = step.current) }
                    }
                    view.current?.let { current -> CurrentCard(current) }
                    view.wrong?.let { wrong -> NoticeBox(wrong, background = CriticalSoftColor, foreground = CriticalTextColor) }
                    if (view.note.isNotEmpty()) {
                        Text(view.note, fontSize = 13.sp, color = Text2Color)
                    }
                    view.buttons.forEach { button -> SetupButtonRow(button = button, onButton = onButton) }
                    view.done?.let { done -> NoticeBox(done, background = GoodSoftColor, foreground = GoodTextColor) }
                }
            }
        }
    }
}

/** The card for a Pegasus that isn't connected: its words, and its buttons ("connect" is the main action). */
@Composable
private fun NoBoardCard(noBoard: NoBoard, onButton: (String) -> Unit) {
    Card {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(noBoard.title, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
            if (noBoard.text.isNotEmpty()) Text(noBoard.text, fontSize = 14.sp, color = Text2Color)
            noBoard.buttons.forEach { button ->
                if (button.id == "connect") {
                    PrimaryButton(text = button.label, onClick = { onButton(button.id) })
                } else {
                    SecondaryButton(text = button.label, onClick = { onButton(button.id) })
                }
            }
        }
    }
}

/** One step of the list: a tick when it is done, and the words in bold when it is the current one. */
@Composable
private fun StepLine(text: String, done: Boolean, current: Boolean) {
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Text("✓", fontSize = 14.sp, color = GoodTextColor, modifier = Modifier.width(16.dp))
        Text(
            text,
            fontSize = 14.sp,
            fontWeight = if (current) FontWeight.SemiBold else FontWeight.Normal,
            color = if (current) TextColor else if (done) GoodTextColor else Text2Color,
        )
    }
}

/** The current step, big: its title (the pieces and their squares) and the words of what to do. */
@Composable
private fun CurrentCard(current: Notice) {
    Card {
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(current.title, fontSize = 22.sp, fontWeight = FontWeight.Bold, color = TextColor)
            Text(current.text, fontSize = 14.sp, color = Text2Color)
        }
    }
}

/** A box of words in a colour: the wrong square's box, and the done card. */
@Composable
private fun NoticeBox(notice: Notice, background: Color, foreground: Color) {
    Column(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(8.dp))
            .background(background)
            .padding(horizontal = 14.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(5.dp),
    ) {
        Text(notice.title, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = foreground)
        Text(notice.text, fontSize = 14.sp, color = TextColor)
    }
}

/** A button of the setup by its id: "all" and "screen" are secondary; others are not shown. */
@Composable
private fun SetupButtonRow(button: Choice, onButton: (String) -> Unit) {
    when (button.id) {
        "all", "screen" -> SecondaryButton(text = button.label, onClick = { onButton(button.id) })
        else -> Unit
    }
}
