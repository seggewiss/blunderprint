package com.blunderprint.app.flow

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.blunderprint.app.Board
import com.blunderprint.app.Core
import com.blunderprint.app.EboardHandoff
import com.blunderprint.app.EboardSettings
import com.blunderprint.app.EboardStatus
import com.blunderprint.app.Pegasus
import com.blunderprint.app.ui.openChessCom

/** What the Pegasus follows on the open board screen: its position, the move that led there, and whether you may move. */
data class BoardShown(val fen: String, val last: String, val interactive: Boolean)

/** The Pegasus: its line under a board screen, its card in Settings, its moves and lights, and the hand-off to Chess.com. */
class BoardFlow(private val app: AppFlow) {
    var status by mutableStateOf<EboardStatus?>(null)
    var settings by mutableStateOf<EboardSettings?>(null)
    var handoff by mutableStateOf<EboardHandoff?>(null)

    /** The line under a board screen, once a board was connected. */
    val line: String?
        get() = status?.takeIf { it.known }?.line

    /** The position of the open board screen, null on a screen the board doesn't follow. */
    val shown: BoardShown?
        get() = when (app.screen) {
            Screen.DRILL -> follow(app.train.drill?.board, app.train.drill?.turn?.last)
            Screen.PUZZLES -> follow(app.train.puzzle?.board, app.train.puzzle?.turn?.last)
            Screen.ENDGAMES -> follow(app.endgames.view?.board)
            Screen.PLAY -> follow(app.play.view?.board)
            Screen.EXERCISE -> follow(app.exercises.view?.board)
            Screen.OWN -> follow(app.own.view?.takeIf { it.follow }?.board)
            else -> null
        }

    private fun follow(board: Board?, last: String? = null): BoardShown? =
        board?.let { BoardShown(it.fen, last.orEmpty(), it.legal.isNotEmpty()) }

    /** The position goes to the board: its lights show the move to copy. */
    suspend fun send(position: BoardShown?) {
        val answer = Core.eboardPosition(
            position?.fen.orEmpty(),
            position?.last.orEmpty(),
            position?.interactive ?: false,
        )
        Pegasus.lights(answer.leds)
        status = Core.eboardStatus()
    }

    /** Turns the lights off, as a screen without a board does (the core's position of none). */
    suspend fun lightsOff() {
        Pegasus.lights(Core.eboardPosition("", "", false).leds)
    }

    /** The board changed: its line and card are read again, and what waits for its pieces goes on. */
    suspend fun changed() {
        status = Core.eboardStatus()
        if (app.screen == Screen.SYNC) settings = Core.eboardSettings()
        // The setup goes on with what stands on the board; the start screen of a recording shows when it matches.
        if (app.screen == Screen.SETUP) app.exercises.showSetup(Core.setupOccupancy())
        if (app.screen == Screen.RECORD && app.record.game == null) app.record.showStart(Core.recordScreen())
    }

    /** A move made on the board is played on the open board screen, as a tap is. */
    fun move(uci: String) {
        when (app.screen) {
            Screen.DRILL -> app.launch { app.train.moveDrill(uci) }
            Screen.PUZZLES -> app.launch { app.train.answerPuzzle(Core.puzzlesMove(uci)) }
            Screen.ENDGAMES -> app.launch { app.endgames.answer(Core.endgamesMove(uci)) }
            Screen.PLAY -> app.launch { app.play.view = Core.playMove(uci) }
            Screen.OWN -> if (app.own.view?.follow == true) app.launch { app.own.show(Core.ownMove(uci)) }
            Screen.EXERCISE -> app.launch { app.exercises.answer(Core.exerciseMove(uci)) }
            Screen.RECORD -> if (app.record.game != null) app.launch { app.record.show(Core.recordMove(uci)) }
            else -> Unit
        }
    }

    /** A tap on the line: the board's settings when it's connected, else connecting to it. */
    fun tapLine() {
        if (status?.connected == true) app.screen = Screen.SYNC else Pegasus.connect(app.activity)
    }

    /** A button of the Electronic board card: connect, disconnect, or forget the board. */
    fun button(id: String) {
        when (id) {
            "connect" -> Pegasus.connect(app.activity)
            "disconnect" -> Pegasus.disconnect()
            "forget" -> {
                Pegasus.disconnect()
                app.launch { settings = Core.eboardForget() }
            }
        }
    }

    /** Play on Chess.com: the board is let go and the Chess.com app opens. Train shows the banner until it's taken back. */
    suspend fun handOff() {
        handoff = Pegasus.release(app.activity)
        openChessCom(app.activity)
    }

    /** Take the board back: it connects again, and the banner goes. */
    fun takeBack() {
        app.launch {
            Pegasus.takeBack(app.activity)
            handoff = null
        }
    }
}
