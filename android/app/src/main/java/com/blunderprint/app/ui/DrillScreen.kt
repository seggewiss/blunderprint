package com.blunderprint.app.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Switch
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.Categories
import com.blunderprint.app.DrillView

/**
 * The Drill screen: one card, or the Train 10 min session's card. The board stays at the top and the rest scrolls
 * under it. [view] is null while the card loads. [checking] is true while Stockfish judges a move: the board
 * waits and Skip gives way to "Checking your move…".
 *
 * Wrong card? opens its sheet ([DrillView.wrong] lists the actions); the category action loads [categories] and
 * shows them. A toast from the core shows in a snackbar, with Undo when the core says so.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DrillScreen(
    view: DrillView?,
    checking: Boolean,
    categories: Categories?,
    onMove: (String) -> Unit,
    onStep: (Int) -> Unit,
    onShow: (String) -> Unit,
    onSkip: () -> Unit,
    onNext: () -> Unit,
    onLeave: () -> Unit,
    onWrong: (String) -> Unit,
    onOpenCategories: () -> Unit,
    onCategory: (String) -> Unit,
    onUndo: () -> Unit,
    onShare: () -> Unit,
    onIncludeAll: (Boolean) -> Unit,
    boardLine: String? = null,
    onBoardLine: () -> Unit = {},
) {
    val snackbar = remember { SnackbarHostState() }
    var openWrong by remember { mutableStateOf(false) }
    var choosing by remember { mutableStateOf(false) }

    LaunchedEffect(view) {
        val current = view ?: return@LaunchedEffect
        val message = current.toast ?: return@LaunchedEffect
        val result = snackbar.showSnackbar(message, actionLabel = if (current.undo) "Undo" else null)
        if (result == SnackbarResult.ActionPerformed) onUndo()
    }

    Scaffold(
        containerColor = BackgroundColor,
        snackbarHost = { SnackbarHost(snackbar) },
    ) { padding ->
        if (view == null) {
            Box(Modifier.fillMaxSize().padding(padding), contentAlignment = Alignment.Center) {
                CircularProgressIndicator(color = ProgressColor)
            }
        } else {
            Column(Modifier.fillMaxSize().padding(padding)) {
                Column(Modifier.padding(horizontal = 8.dp)) {
                    SessionTop(
                        text = view.top,
                        close = view.session,
                        label = if (view.session) "Leave the session" else "Back to Train",
                        onClose = onLeave,
                    )
                }
                view.board?.let { board ->
                    ChessBoard(
                        board = board,
                        onMove = onMove,
                        modifier = Modifier.padding(horizontal = 16.dp),
                        interactive = !checking,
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
                    if (view.state != "locked") view.turn?.let { TurnLine(it) }
                    view.error?.let { Text(it, fontSize = 14.sp, color = CriticalTextColor) }
                    if (view.state == "empty" || view.state == "done") {
                        view.empty?.let { empty ->
                            Card {
                                Text(empty.title, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
                                Text(empty.text, fontSize = 14.sp, color = Text2Color)
                            }
                        }
                        if (view.state == "done") {
                            PrimaryButton(text = view.nextLabel.ifEmpty { "Finish" }, onClick = onNext)
                        }
                        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                            Text(
                                "Include cards that aren't due",
                                fontSize = 15.sp,
                                color = TextColor,
                                modifier = Modifier.weight(1f),
                            )
                            Switch(checked = view.includeAll, onCheckedChange = onIncludeAll)
                        }
                    } else if (view.state == "locked") {
                        view.result?.let { VerdictBox(it) }
                        view.solution?.let { SolutionBox(it, onStep = onStep, onShow = onShow) }
                        view.category?.let { CategoryBox(it) }
                        PrimaryButton(text = view.nextLabel.ifEmpty { "Next card" }, onClick = onNext)
                        SecondaryButton(text = "Share PGN…", onClick = onShare)
                        WrongLink(onClick = { openWrong = true })
                    } else {
                        if (checking) {
                            Text("Checking your move…", fontSize = 15.sp, color = Text2Color)
                        } else {
                            SecondaryButton(text = "Skip", onClick = onSkip)
                        }
                        Text("One move. A wrong one ends the card, and so does Skip.", fontSize = 13.sp, color = Text2Color)
                        WrongLink(onClick = { openWrong = true })
                    }
                }
            }
        }
    }

    if (openWrong && view != null) {
        ModalBottomSheet(onDismissRequest = { openWrong = false }, containerColor = SurfaceColor) {
            Column(Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, bottom = 20.dp)) {
                view.wrong.forEach { action ->
                    Column(
                        Modifier
                            .fillMaxWidth()
                            .defaultMinSize(minHeight = 44.dp)
                            .clickable {
                                openWrong = false
                                if (action.id.contains("categ", ignoreCase = true)) {
                                    choosing = true
                                    onOpenCategories()
                                } else {
                                    onWrong(action.id)
                                }
                            }
                            .padding(vertical = 12.dp),
                        verticalArrangement = Arrangement.spacedBy(3.dp),
                    ) {
                        Text(action.title, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = TextColor)
                        Text(action.text, fontSize = 13.sp, color = Text2Color)
                    }
                }
            }
        }
    }

    val list = categories
    if (choosing && list != null) {
        AlertDialog(
            onDismissRequest = { choosing = false },
            containerColor = SurfaceColor,
            titleContentColor = TextColor,
            textContentColor = Text2Color,
            title = { Text("Wrong category…", fontWeight = FontWeight.Bold) },
            text = {
                Column {
                    Text("Choose the right kind of mistake. Your focus and statistics follow it.", fontSize = 14.sp)
                    list.categories.forEach { name ->
                        TextButton(
                            onClick = {
                                choosing = false
                                onCategory(name)
                            },
                        ) {
                            Text(
                                name,
                                fontSize = 15.sp,
                                color = if (name == list.current) AccentTextColor else TextColor,
                            )
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = { choosing = false }) {
                    Text("Cancel", color = TextColor)
                }
            },
        )
    }
}

/** The "Wrong card?" link under a card: it opens the sheet. Shared with the puzzles. */
@Composable
internal fun WrongLink(onClick: () -> Unit) {
    TextButton(onClick = onClick, modifier = Modifier.fillMaxWidth()) {
        Text("Wrong card?", fontSize = 14.sp, color = AccentTextColor)
    }
}
