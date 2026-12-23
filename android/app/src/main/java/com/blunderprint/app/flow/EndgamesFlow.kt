package com.blunderprint.app.flow

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.blunderprint.app.Core
import com.blunderprint.app.EndgameView
import com.blunderprint.app.EndgamesMenu
import com.blunderprint.app.ui.EndgamesScreen
import kotlinx.coroutines.delay

/** The Endgames: the list of topics, and a position being played ([view], null on the list). */
class EndgamesFlow(private val app: AppFlow) {
    var menu by mutableStateOf<EndgamesMenu?>(null)
    var message by mutableStateOf<String?>(null)
    var view by mutableStateOf<EndgameView?>(null)

    fun open() {
        app.train.notice = null
        view = null
        message = null
        app.screen = Screen.ENDGAMES
    }

    suspend fun reload() {
        menu = Core.endgamesScreen()
    }

    suspend fun start(topic: String) {
        message = null
        view = Core.endgamesStart(topic)
    }

    /** A move, or another step that is written to the log. */
    fun answer(next: EndgameView) {
        view = next
        app.answered()
    }

    suspend fun continueLine() {
        val shown = view ?: return
        if (shown.thenContinue) {
            delay(shown.delayMs)
            view = Core.endgamesContinue()
        }
    }

    /** Leaves a position being played, back to the list of topics. */
    suspend fun leave() {
        view = null
        reload()
    }

    /** Done for today: the log's words show on the list. */
    suspend fun finishDay() {
        message = Core.endgamesDone()
        leave()
        app.answered()
    }
}

@Composable
fun EndgamesScreens(app: AppFlow) {
    val endgames = app.endgames
    EndgamesScreen(
        menu = endgames.menu,
        view = endgames.view,
        message = endgames.message,
        onBack = { app.back() },
        onStart = { topic -> app.launch { endgames.start(topic) } },
        onDone = { app.launch { endgames.finishDay() } },
        onMove = { uci -> app.launch { endgames.answer(Core.endgamesMove(uci)) } },
        onTakeback = { app.launch { endgames.view = Core.endgamesTakeback() } },
        onPlayOn = { app.launch { endgames.view = Core.endgamesPlayon() } },
        onHint = { app.launch { endgames.view = Core.endgamesHint() } },
        onGiveUp = { app.launch { endgames.answer(Core.endgamesGiveup()) } },
        onAgain = { app.launch { endgames.answer(Core.endgamesAgain()) } },
        onNext = { app.launch { endgames.answer(Core.endgamesNext()) } },
        boardLine = app.board.line,
        onBoardLine = { app.board.tapLine() },
    )
}
