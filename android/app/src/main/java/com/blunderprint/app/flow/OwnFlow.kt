package com.blunderprint.app.flow

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.blunderprint.app.Core
import com.blunderprint.app.OwnView
import com.blunderprint.app.ui.OwnScreen
import kotlinx.coroutines.delay

/** The exercises on your own games: Play it out, What's hanging? and Where did it go wrong? */
class OwnFlow(private val app: AppFlow) {
    var view by mutableStateOf<OwnView?>(null)
    private var back = Screen.TRAIN  // where it was opened

    /** Opens an exercise ("playout", "hanging", "spot"), on one game with [gameId]. */
    suspend fun open(kind: String, back: Screen, gameId: Int = 0) {
        app.train.notice = null
        view = null
        this.back = back
        app.screen = Screen.OWN
        view = Core.ownOpen(kind, gameId)
    }

    /** Shows an answer of the exercise. A closed one leaves: for its game, or back to where it was opened. */
    suspend fun show(next: OwnView) {
        if (app.screen != Screen.OWN) return
        if (!next.closed) {
            view = next
            return
        }
        view = null
        app.train.notice = next.message.takeIf { it.isNotEmpty() && back != Screen.TODAY }  // Today's own cards say it
        app.answered()
        val game = next.game
        when {
            game != null -> app.games.open(game.id, game.ply, if (back == Screen.GAME) app.games.back else back)
            else -> app.screen = back
        }
    }

    suspend fun continueLine() {
        val shown = view ?: return
        if (shown.thenContinue) {
            delay(shown.delayMs)
            show(Core.ownContinue())
        }
    }
}

@Composable
fun OwnScreens(app: AppFlow) {
    val own = app.own
    OwnScreen(
        view = own.view,
        onBack = { app.back() },
        onMove = { uci -> app.launch { own.show(Core.ownMove(uci)) } },
        onSquare = { square -> app.launch { own.show(Core.ownSquare(square)) } },
        onButton = { id -> app.launch { own.show(Core.ownButton(id)) } },
        onRow = { key -> app.launch { own.show(Core.ownRow(key)) } },
        boardLine = app.board.line,
        onBoardLine = { app.board.tapLine() },
    )
}
