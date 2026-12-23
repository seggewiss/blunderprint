package com.blunderprint.app.ui

import android.content.Context
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.PlaySetup
import com.blunderprint.app.PlayView
import com.blunderprint.app.R

/**
 * Train › Play: the setup ([setup] is null while it loads), the wait for an opponent, the game and the result. The
 * game itself runs in Python; the screen shows its [view], which the caller polls. [error] is the words of a start
 * that failed. [boardLine] is the Pegasus's line, shown when a board was ever connected.
 */
@Composable
fun PlayScreen(
    setup: PlaySetup?,
    view: PlayView?,
    error: String?,
    boardLine: String?,
    onBack: () -> Unit,
    onStart: (opponent: String, clock: String, rated: Boolean, friend: String, level: Int, colour: String) -> Unit,
    onContinue: () -> Unit,
    onConnectLichess: () -> Unit,
    onStopLooking: () -> Unit,
    onMove: (String) -> Unit,
    onAction: (String) -> Unit,
    onOffer: (kind: String, accept: Boolean) -> Unit,
    onOpenGame: (Int) -> Unit,
    onNewGame: () -> Unit,
    onChessCom: () -> Unit,
    onBoardLine: () -> Unit,
    onRecord: () -> Unit,
    backLabel: String = "Back to Train",
) {
    Column(Modifier.fillMaxSize().safeDrawingPadding()) {
        Column(
            Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            BackBar(title = setup?.title.orEmpty(), backLabel = backLabel, onBack = onBack)
            val current = view
            if (current == null || current.state == "idle") {
                if (setup == null) {
                    Box(Modifier.fillMaxWidth().padding(top = 48.dp), contentAlignment = Alignment.Center) {
                        CircularProgressIndicator(color = ProgressColor)
                    }
                } else {
                    PlaySetupBody(
                        setup = setup,
                        error = error,
                        onStart = onStart,
                        onContinue = onContinue,
                        onConnectLichess = onConnectLichess,
                        onChessCom = onChessCom,
                        onRecord = onRecord,
                    )
                }
            } else if (current.state == "waiting") {
                Card {
                    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        Text(current.waitingText, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
                        SecondaryButton(text = "Stop looking", onClick = onStopLooking)
                    }
                }
            } else {
                PlayGame(
                    view = current,
                    boardLine = boardLine,
                    onBoardLine = onBoardLine,
                    onMove = onMove,
                    onAction = onAction,
                    onOffer = onOffer,
                    onOpenGame = onOpenGame,
                    onNewGame = onNewGame,
                )
            }
        }
    }
}

/** The setup: the words, a resume or sign-in card, the choices of the game and the Play on Chess.com row. */
@Composable
private fun PlaySetupBody(
    setup: PlaySetup,
    error: String?,
    onStart: (String, String, Boolean, String, Int, String) -> Unit,
    onContinue: () -> Unit,
    onConnectLichess: () -> Unit,
    onChessCom: () -> Unit,
    onRecord: () -> Unit,
) {
    var opponent by remember { mutableStateOf("seek") }
    var clock by remember(setup.defaultClock) { mutableStateOf(setup.defaultClock) }
    var rated by remember { mutableStateOf(true) }
    var friend by remember { mutableStateOf("") }
    var level by remember { mutableIntStateOf(1) }
    var colour by remember(setup.colours) { mutableStateOf(setup.colours.firstOrNull()?.id.orEmpty()) }

    Text(setup.text, fontSize = 14.sp, color = Text2Color)
    error?.let { Text(it, fontSize = 14.sp, color = CriticalTextColor) }

    setup.resume?.let { resume ->
        Card {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(resume.text, fontSize = 15.sp, color = TextColor)
                PrimaryButton(text = resume.button, onClick = onContinue)
            }
        }
    }

    setup.need?.let { need ->
        Card {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(need.text, fontSize = 15.sp, color = TextColor)
                PrimaryButton(text = need.button, onClick = onConnectLichess)
            }
        }
    }

    if (setup.need == null) {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                setup.opponents.forEach { choice ->
                    Segment(
                        label = choice.label,
                        selected = opponent == choice.id,
                        onClick = { opponent = choice.id },
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                setup.clocks.forEach { choice ->
                    Segment(
                        label = choice,
                        selected = clock == choice,
                        onClick = { clock = choice },
                        modifier = Modifier.weight(1f),
                    )
                }
            }
            if (opponent != "ai") {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text("Rated", fontSize = 15.sp, color = TextColor, modifier = Modifier.weight(1f))
                    Switch(checked = rated, onCheckedChange = { rated = it })
                }
            }
            if (opponent == "friend") {
                OutlinedTextField(
                    value = friend,
                    onValueChange = { friend = it },
                    label = { Text("Lichess username") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
            if (opponent == "ai") {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Level", fontSize = 15.sp, color = TextColor, modifier = Modifier.weight(1f))
                    SecondaryButton(
                        text = "−",
                        onClick = { if (level > 1) level-- },
                        modifier = Modifier.width(56.dp).height(44.dp),
                    )
                    Text("$level", fontSize = 17.sp, fontWeight = FontWeight.SemiBold, color = TextColor)
                    SecondaryButton(
                        text = "+",
                        onClick = { if (level < 8) level++ },
                        modifier = Modifier.width(56.dp).height(44.dp),
                    )
                }
            }
            if (opponent != "seek") {
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    setup.colours.forEach { choice ->
                        Segment(
                            label = choice.label,
                            selected = colour == choice.id,
                            onClick = { colour = choice.id },
                            modifier = Modifier.weight(1f),
                        )
                    }
                }
            }
            val label = when (opponent) {
                "friend" -> setup.buttons.friend
                "ai" -> setup.buttons.ai
                else -> setup.buttons.seek
            }
            PrimaryButton(
                text = label,
                enabled = setup.canPlay && (opponent != "friend" || friend.isNotBlank()),
                onClick = {
                    onStart(
                        opponent,
                        clock,
                        rated && opponent != "ai",
                        if (opponent == "friend") friend.trim() else "",
                        level,
                        colour,
                    )
                },
            )
        }
    }

    Card {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(setup.chessCom.title, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = TextColor)
            Text(setup.chessCom.text, fontSize = 13.sp, color = Text2Color)
            SecondaryButton(text = setup.chessCom.button, onClick = onChessCom)
        }
    }

    // The row to record a game played over the board: it opens the recording screen.
    Card(modifier = Modifier.clickable(role = Role.Button, onClick = onRecord)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Text("Record a game on the board", fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = TextColor)
                Text("A game over the board on the Pegasus; it goes to Games.", fontSize = 13.sp, color = Text2Color)
            }
            Icon(painter = painterResource(R.drawable.ic_chevron_right), contentDescription = null, tint = Text2Color)
        }
    }
}

/**
 * The game: the opponent's clock, the board, my clock, the Pegasus line, the status, an offer, the buttons, and the
 * result when it's over. Resign asks first. Clocks under 60 s are red ([PlayPerson.low]).
 */
@Composable
private fun PlayGame(
    view: PlayView,
    boardLine: String?,
    onBoardLine: () -> Unit,
    onMove: (String) -> Unit,
    onAction: (String) -> Unit,
    onOffer: (kind: String, accept: Boolean) -> Unit,
    onOpenGame: (Int) -> Unit,
    onNewGame: () -> Unit,
) {
    val context = LocalContext.current
    var confirmResign by remember { mutableStateOf(false) }

    view.opp?.let { ClockLine(name = it.name, clock = it.clock, low = it.low) }
    view.board?.let { board -> ChessBoard(board = board, onMove = onMove) }
    view.me?.let { ClockLine(name = it.name, clock = it.clock, low = it.low) }
    boardLine?.let { PegasusLine(line = it, onClick = onBoardLine) }
    if (view.status.isNotEmpty()) {
        Text(spansText(view.status), fontSize = 14.sp, color = TextColor)
    }

    view.offer?.let { offer ->
        Card {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(offer.text, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = TextColor)
                PrimaryButton(text = offer.accept, onClick = { onOffer(offer.kind, true) })
                SecondaryButton(text = offer.decline, onClick = { onOffer(offer.kind, false) })
            }
        }
    }

    view.buttons.forEach { action ->
        SecondaryButton(
            text = action.label,
            enabled = action.enabled,
            onClick = {
                if (action.id == "resign") {
                    confirmResign = true
                } else if (action.id == "website") {
                    openWebsite(context, view.url)
                } else {
                    onAction(action.id)
                }
            },
        )
    }

    view.over?.let { over ->
        Card {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (over.result.isNotEmpty()) {
                    Text(over.result, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
                }
                Text(over.text, fontSize = 14.sp, color = TextColor)
                Text(
                    "It's in the Games tab now and gets analysed there. Next: write down your own thoughts on the " +
                        "game first, then look at the engine. No rematch on tilt.",
                    fontSize = 14.sp,
                    color = Text2Color,
                )
            }
        }
        over.gameId?.let { id ->
            PrimaryButton(text = "Open the game", onClick = { onOpenGame(id) })
        }
        SecondaryButton(text = "New game", onClick = onNewGame)
    }

    if (confirmResign) {
        AlertDialog(
            onDismissRequest = { confirmResign = false },
            containerColor = SurfaceColor,
            titleContentColor = TextColor,
            title = { Text("Resign this game?", fontWeight = FontWeight.Bold) },
            confirmButton = {
                TextButton(
                    onClick = {
                        confirmResign = false
                        onAction("resign")
                    },
                ) {
                    Text("Resign", color = CriticalTextColor)
                }
            },
            dismissButton = {
                TextButton(onClick = { confirmResign = false }) {
                    Text("Keep playing", color = TextColor)
                }
            },
        )
    }
}

/** A player's name and clock on one line; the clock is red under 60 s. */
@Composable
private fun ClockLine(name: String, clock: String, low: Boolean) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text(
            name,
            fontSize = 15.sp,
            fontWeight = FontWeight.SemiBold,
            color = TextColor,
            modifier = Modifier.weight(1f),
        )
        Text(
            clock,
            fontSize = 22.sp,
            fontWeight = FontWeight.Bold,
            color = if (low) CriticalTextColor else TextColor,
        )
    }
}

/** Opens the Chess.com app, or chess.com/play in the browser when the app isn't installed. */
fun openChessCom(context: Context) {
    val launch = context.packageManager.getLaunchIntentForPackage("com.chess")
    if (launch != null) {
        context.startActivity(launch)
    } else {
        openWebsite(context, "https://www.chess.com/play")
    }
}
