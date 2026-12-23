package com.blunderprint.app.flow

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.blunderprint.app.Core
import com.blunderprint.app.LichessSettings
import com.blunderprint.app.PlayService
import com.blunderprint.app.PlaySetup
import com.blunderprint.app.PlayView
import com.blunderprint.app.ui.PlayScreen
import com.blunderprint.app.ui.openWebsite
import kotlinx.coroutines.delay

/** A game on Lichess, from its setup to its result, and the Lichess sign-in it needs. */
class PlayFlow(private val app: AppFlow) {
    var setup by mutableStateOf<PlaySetup?>(null)
    var view by mutableStateOf<PlayView?>(null)
    var error by mutableStateOf<String?>(null)
    var back by mutableStateOf(Screen.TRAIN)  // where Play goes back to

    var lichess by mutableStateOf<LichessSettings?>(null)
    var lichessError by mutableStateOf<String?>(null)

    fun open(back: Screen) {
        this.back = back
        app.screen = Screen.PLAY
    }

    /** Starts a game from the setup. */
    suspend fun start(opponent: String, clock: String, rated: Boolean, friend: String, level: Int, colour: String) {
        error = null
        val next = Core.playStart(opponent, clock, rated, friend, level, colour)
        error = next.error
        run(next)
    }

    /** Continues the game still going on. */
    suspend fun resume() = run(Core.playResume())

    /** A game that has begun runs in the PlayService, with the screen off. */
    private fun run(next: PlayView) {
        view = next
        if (next.state == "waiting" || next.state == "playing") PlayService.start(app.activity)
    }

    /** New game, after a finished one: the setup comes back. */
    suspend fun newGame() {
        error = null
        view = Core.playNew()
        setup = Core.playScreen()
    }

    /** Reads the game's view every 300 ms while the Play screen shows. */
    suspend fun poll() {
        while (true) {
            view = Core.playView()
            delay(300)
        }
    }

    // ---- the Lichess sign-in

    /** Lichess's own page opens in the browser, and the card polls until it's done. */
    suspend fun connectLichess() {
        lichessError = null
        val url = Core.lichessConnect()
        if (url.isNotEmpty()) openWebsite(app.activity, url)
        lichess = Core.lichessSettings()
    }

    /** One poll of the sign-in. When it's done, the Play setup is read again: it may now offer games. */
    suspend fun pollLichess(): Boolean {
        val poll = Core.lichessPoll()
        lichess = poll.settings
        lichessError = poll.error.ifEmpty { null }
        if (poll.done && app.screen == Screen.PLAY) setup = Core.playScreen()
        return poll.done
    }

    /** Polls the sign-in every second while the card waits for the browser's approval. */
    suspend fun awaitLichess() {
        if (lichess?.waiting != true) return
        while (!pollLichess()) delay(1000)
    }

    /** A button of the Lichess card: connect (or connect again), stop waiting, or disconnect. */
    suspend fun lichessButton(id: String) {
        lichessError = null
        when (id) {
            "connect", "again" -> connectLichess()
            "stop" -> lichess = Core.lichessStop()
            "disconnect" -> lichess = Core.lichessDisconnect()
        }
    }
}

@Composable
fun PlayScreens(app: AppFlow) {
    val play = app.play
    PlayScreen(
        setup = play.setup,
        view = play.view,
        error = play.error,
        boardLine = app.board.line,
        onBack = { app.back() },
        backLabel = if (play.back == Screen.TODAY) "Back to Today" else "Back to Train",
        onStart = { opponent, clock, rated, friend, level, colour ->
            app.launch { play.start(opponent, clock, rated, friend, level, colour) }
        },
        onContinue = { app.launch { play.resume() } },
        onConnectLichess = { app.launch { play.connectLichess() } },
        onStopLooking = { app.launch { play.view = Core.playStop() } },
        onMove = { uci -> app.launch { play.view = Core.playMove(uci) } },
        onAction = { id -> app.launch { play.view = Core.playAction(id) } },
        onOffer = { kind, accept -> app.launch { play.view = Core.playOffer(kind, accept) } },
        onOpenGame = { id -> app.launch { app.games.open(id) } },
        onNewGame = { app.launch { play.newGame() } },
        onChessCom = { app.launch { app.board.handOff() } },
        onBoardLine = { app.board.tapLine() },
        onRecord = { app.launch { app.record.open() } },
    )
}
