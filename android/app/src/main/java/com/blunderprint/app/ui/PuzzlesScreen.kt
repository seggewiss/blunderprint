package com.blunderprint.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.PuzzleView
import com.blunderprint.app.PuzzlesSetup
import com.blunderprint.app.R

/**
 * The Puzzles screen. With no [view] it is the setup: the account line, a theme and a difficulty to choose, and
 * Start puzzles ([loading] while the batch comes from Lichess). With a [view] it is the session: the board at the
 * top, then the turn, the verdict of a locked puzzle, its line and category, and the buttons.
 */
@Composable
fun PuzzlesScreen(
    setup: PuzzlesSetup?,
    loading: Boolean,
    view: PuzzleView?,
    onBack: () -> Unit,
    onStart: (theme: String, difficulty: String) -> Unit,
    onEnd: () -> Unit,
    onMove: (String) -> Unit,
    onStep: (Int) -> Unit,
    onShow: (String) -> Unit,
    onSkip: () -> Unit,
    onNext: () -> Unit,
    onShare: () -> Unit,
    boardLine: String? = null,
    onBoardLine: () -> Unit = {},
) {
    // No puzzle to play ("none": Lichess sent only puzzles played here; "error": couldn't load them): the setup again,
    // with what happened above it, as the desktop shows it ("Press Start puzzles to try again.").
    val problem = view?.takeIf { it.state == "none" || it.state == "error" }
    if (view == null || problem != null) {
        Scaffold(containerColor = BackgroundColor) { padding ->
            Column(
                Modifier.fillMaxSize().padding(padding).padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                BackBar(title = "Puzzles", backLabel = "Back to Train", onBack = onBack)
                if (problem != null) {
                    Card {
                        Text(problem.heading, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
                        problem.error?.let { Text(it, fontSize = 14.sp, color = CriticalTextColor) }
                        if (problem.message.isNotEmpty()) {
                            Text(problem.message, fontSize = 14.sp, color = Text2Color)
                        }
                    }
                }
                if (setup == null) {
                    if (problem != null) return@Column
                    Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
                        CircularProgressIndicator(color = ProgressColor)
                    }
                } else {
                    PuzzlesSetupBody(setup = setup, loading = loading, onStart = onStart)
                }
            }
        }
        return
    }

    val snackbar = remember { SnackbarHostState() }
    LaunchedEffect(view) {
        val message = view.toast ?: return@LaunchedEffect
        snackbar.showSnackbar(message)
    }

    Scaffold(
        containerColor = BackgroundColor,
        snackbarHost = { SnackbarHost(snackbar) },
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            Column(Modifier.padding(horizontal = 8.dp)) {
                SessionTop(text = view.top, close = true, label = "End the session", onClose = onEnd)
            }
            view.board?.let { board ->
                ChessBoard(
                    board = board,
                    onMove = onMove,
                    modifier = Modifier.padding(horizontal = 16.dp),
                    interactive = view.state == "play",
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
                when (view.state) {
                    "play" -> {
                        view.turn?.let { TurnLine(it) }
                        SecondaryButton(text = "Skip", onClick = onSkip)
                        Text(
                            "One wrong move ends the puzzle, and so does Skip.",
                            fontSize = 13.sp,
                            color = Text2Color,
                        )
                    }
                    "locked" -> {
                        view.result?.let { VerdictBox(it) }
                        view.solution?.let { SolutionBox(it, onStep = onStep, onShow = onShow) }
                        view.category?.let { CategoryBox(it) }
                        PrimaryButton(text = view.nextLabel.ifEmpty { "Next puzzle" }, onClick = onNext)
                        SecondaryButton(text = "Share PGN…", onClick = onShare)
                    }
                }
            }
        }
    }
}

/** The setup's body: the account line, the two choices, the difficulty note and Start puzzles. */
@Composable
private fun ColumnScope.PuzzlesSetupBody(setup: PuzzlesSetup, loading: Boolean, onStart: (String, String) -> Unit) {
    var theme by remember(setup) { mutableStateOf(setup.themes.firstOrNull()?.first ?: "") }
    var difficulty by remember(setup) { mutableStateOf(setup.difficulty) }
    Text(setup.account, fontSize = 14.sp, color = Text2Color)
    ChoiceField(label = "Theme", options = setup.themes, selected = theme, onSelect = { theme = it })
    ChoiceField(label = "Difficulty", options = setup.difficulties, selected = difficulty, onSelect = { difficulty = it })
    Text(setup.difficultyNote, fontSize = 13.sp, color = Text2Color)
    Spacer(Modifier.weight(1f))
    if (loading) {
        Text("Loading puzzles from Lichess…", fontSize = 15.sp, color = TextColor)
    } else {
        PrimaryButton(text = "Start puzzles", onClick = { onStart(theme, difficulty) })
    }
    Text(setup.prompt, fontSize = 13.sp, color = Text2Color, modifier = Modifier.fillMaxWidth())
}

/** A label and a field that shows the chosen option; tapping it opens the options. [options] are (key, label). */
@Composable
private fun ChoiceField(label: String, options: List<Pair<String, String>>, selected: String, onSelect: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    val shown = options.firstOrNull { it.first == selected }?.second ?: ""
    val shape = RoundedCornerShape(8.dp)
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        SectionLabel(label)
        Box {
            Row(
                Modifier
                    .fillMaxWidth()
                    .height(48.dp)
                    .clip(shape)
                    .background(SurfaceColor)
                    .border(1.dp, BorderColor, shape)
                    .clickable { open = true }
                    .padding(horizontal = 12.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(shown, fontSize = 15.sp, color = TextColor, modifier = Modifier.weight(1f))
                Icon(
                    painter = painterResource(R.drawable.ic_chevron_down),
                    contentDescription = null,
                    tint = Text2Color,
                )
            }
            DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
                options.forEach { (key, name) ->
                    DropdownMenuItem(
                        text = { Text(name, fontSize = 15.sp) },
                        onClick = {
                            open = false
                            onSelect(key)
                        },
                    )
                }
            }
        }
    }
}
