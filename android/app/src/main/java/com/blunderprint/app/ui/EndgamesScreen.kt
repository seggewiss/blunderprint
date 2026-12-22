package com.blunderprint.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.EndgameView
import com.blunderprint.app.EndgamesMenu
import com.blunderprint.app.Topic

/**
 * The Endgames screen. With no [view] it is the list of topics: the intro, the method of the chosen topic and
 * Start. With a [view] it is the position being played: the board at the top, the prompt, the lesson, the feedback
 * and the buttons the core enables. [message] is the words of Done for today.
 */
@Composable
fun EndgamesScreen(
    menu: EndgamesMenu?,
    view: EndgameView?,
    message: String?,
    onBack: () -> Unit,
    onStart: (String) -> Unit,
    onDone: () -> Unit,
    onMove: (String) -> Unit,
    onTakeback: () -> Unit,
    onPlayOn: () -> Unit,
    onHint: () -> Unit,
    onGiveUp: () -> Unit,
    onAgain: () -> Unit,
    onNext: () -> Unit,
    boardLine: String? = null,
    onBoardLine: () -> Unit = {},
) {
    if (view == null) {
        Scaffold(containerColor = BackgroundColor) { padding ->
            Column(
                Modifier
                    .fillMaxSize()
                    .padding(padding)
                    .padding(16.dp)
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                BackBar(title = "Endgames", backLabel = "Back to Train", onBack = onBack)
                if (menu == null) {
                    Box(Modifier.fillMaxWidth().padding(top = 48.dp), contentAlignment = Alignment.Center) {
                        CircularProgressIndicator(color = ProgressColor)
                    }
                } else {
                    EndgamesList(menu = menu, message = message, onStart = onStart, onDone = onDone)
                }
            }
        }
        return
    }

    val snackbar = remember { SnackbarHostState() }
    LaunchedEffect(view) {
        val toast = view.toast ?: return@LaunchedEffect
        snackbar.showSnackbar(toast)
    }

    Scaffold(
        containerColor = BackgroundColor,
        snackbarHost = { SnackbarHost(snackbar) },
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            Column(Modifier.padding(horizontal = 8.dp)) {
                SessionTop(text = view.top, close = false, label = "Back to Endgames", onClose = onBack)
            }
            view.board?.let { board ->
                ChessBoard(
                    board = board,
                    onMove = onMove,
                    modifier = Modifier.padding(horizontal = 16.dp),
                    interactive = view.state == "player",
                )
            }
            boardLine?.let { PegasusLine(line = it, onClick = onBoardLine) }
            Column(
                Modifier
                    .weight(1f)
                    .verticalScroll(rememberScrollState())
                    .padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                view.error?.let { Text(it, fontSize = 14.sp, color = CriticalTextColor) }
                if (view.prompt.isNotEmpty()) {
                    Text(view.prompt, fontSize = 15.sp, fontWeight = FontWeight.Bold, color = TextColor)
                }
                if (view.lesson.isNotEmpty()) {
                    Text(spansText(view.lesson), fontSize = 14.sp, color = Text2Color)
                }
                if (view.setup.isNotEmpty()) {
                    Text(view.setup, fontSize = 14.sp, color = Text2Color)
                }
                if (view.feedback.isNotEmpty()) {
                    Text(spansText(view.feedback), fontSize = 14.sp, color = TextColor)
                }
                val b = view.buttons
                if (b.takeback && b.takebackPrimary) {
                    PrimaryButton(text = "Take back", onClick = onTakeback)
                }
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (b.takeback && !b.takebackPrimary) {
                        SecondaryButton(
                            text = "Take back",
                            onClick = onTakeback,
                            modifier = Modifier.weight(1f).height(48.dp),
                        )
                    }
                    if (b.hint) {
                        SecondaryButton(text = "Hint", onClick = onHint, modifier = Modifier.weight(1f).height(48.dp))
                    }
                    if (b.giveup) {
                        SecondaryButton(
                            text = "Give up",
                            onClick = onGiveUp,
                            modifier = Modifier.weight(1f).height(48.dp),
                        )
                    }
                }
                if (b.playon) {
                    SecondaryButton(text = "Play on", onClick = onPlayOn)
                }
                if (b.again.isNotEmpty()) {
                    SecondaryButton(text = b.again, onClick = onAgain)
                }
                if (b.next) {
                    PrimaryButton(text = "Next position", onClick = onNext)
                }
                SecondaryButton(text = "Done for today", onClick = onDone)
            }
        }
    }
}

/** The topics, the intro, the method (or its link) and Start. [message] is the words of the last Done for today. */
@Composable
private fun EndgamesList(menu: EndgamesMenu, message: String?, onStart: (String) -> Unit, onDone: () -> Unit) {
    var selectedId by remember(menu) {
        mutableStateOf(menu.topics.firstOrNull { it.selected }?.id ?: menu.topics.firstOrNull()?.id ?: "")
    }
    val chosen = menu.topics.firstOrNull { it.id == selectedId }
    var methodOpen by remember(menu, selectedId) { mutableStateOf(chosen?.showMethod ?: false) }

    menu.topics.forEach { topic ->
        TopicRow(topic = topic, selected = topic.id == selectedId, onClick = { selectedId = topic.id })
    }
    if (chosen != null && chosen.intro.isNotEmpty()) {
        Text(chosen.intro, fontSize = 14.sp, color = Text2Color)
    }
    if (chosen != null && chosen.method.isNotEmpty()) {
        // The desktop's words: "Show the method", and "Hide" while it is open.
        TextButton(onClick = { methodOpen = !methodOpen }) {
            Text(if (methodOpen) "Hide" else "Show the method", fontSize = 14.sp, color = AccentTextColor)
        }
        if (methodOpen) {
            chosen.method.forEach { step -> Text(spansText(step), fontSize = 14.sp, color = TextColor) }
        }
    }
    if (menu.sessionLine.isNotEmpty()) {
        Text(menu.sessionLine, fontSize = 13.sp, color = Text2Color)
    }
    message?.let { Text(it, fontSize = 14.sp, color = TextColor) }
    PrimaryButton(text = "Start", onClick = { onStart(selectedId) })
    if (menu.canDone) {
        SecondaryButton(text = "Done for today", onClick = onDone)
    }
}

/** One topic: its name (ticked when mastered) and its line. The chosen one is in the accent colours. */
@Composable
private fun TopicRow(topic: Topic, selected: Boolean, onClick: () -> Unit) {
    val shape = RoundedCornerShape(12.dp)
    Column(
        Modifier
            .fillMaxWidth()
            .clip(shape)
            .background(if (selected) AccentSoftColor else SurfaceColor)
            .border(1.dp, if (selected) AccentLineColor else LineColor, shape)
            .clickable(role = Role.Button, onClick = onClick)
            .padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(3.dp),
    ) {
        val name = if (topic.mastered) "\u2713 ${topic.name}" else topic.name
        Text(name, fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = TextColor)
        Text(topic.line, fontSize = 13.sp, color = Text2Color)
    }
}
