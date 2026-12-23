package com.blunderprint.app.flow

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.blunderprint.app.AnalysisWorker
import com.blunderprint.app.Core
import com.blunderprint.app.Pegasus
import com.blunderprint.app.RecordEndView
import com.blunderprint.app.RecordSavedView
import com.blunderprint.app.RecordStartView
import com.blunderprint.app.RecordView
import com.blunderprint.app.ui.RecordScreen

/** A game recorded over the board on the Pegasus: its start, the game, its end and its save. */
class RecordFlow(private val app: AppFlow) {
    var start by mutableStateOf<RecordStartView?>(null)
    var game by mutableStateOf<RecordView?>(null)
    var end by mutableStateOf<RecordEndView?>(null)
    var saved by mutableStateOf<RecordSavedView?>(null)

    /** Record a game, from Play: the start screen, with the start position's lights. */
    suspend fun open() {
        forget()
        showStart(Core.recordScreen())
        app.screen = Screen.RECORD
    }

    fun showStart(view: RecordStartView) {
        start = view
        Pegasus.lights(view.leds)
    }

    /** Shows the game being recorded: its lights show the move to copy. */
    fun show(view: RecordView) {
        game = view
        Pegasus.lights(view.leds)
    }

    /** Saves the recording with the result the dialog chose. The game is in Games, and it's analysed then. */
    suspend fun save(result: String) {
        end = null
        val done = Core.recordSave(result)
        saved = done
        app.board.lightsOff()
        if (done.gameId != null) AnalysisWorker.schedule(app.activity)
        app.answered()
    }

    /** Leaves a recording for Play: the lights go off. */
    suspend fun leave() {
        if (saved == null) Core.recordStop()
        app.board.lightsOff()
        forget()
        app.screen = Screen.PLAY
    }

    fun forget() {
        game = null
        end = null
        saved = null
    }
}

@Composable
fun RecordScreens(app: AppFlow) {
    val record = app.record
    RecordScreen(
        start = record.start,
        view = record.game,
        end = record.end,
        saved = record.saved,
        boardLine = app.board.line,
        onBack = { app.back() },
        onSide = { side -> app.launch { record.showStart(Core.recordSet("side", side)) } },
        onOpponent = { name -> app.launch { record.showStart(Core.recordSet("opponent", name)) } },
        onStart = { app.launch { record.show(Core.recordBegin()) } },
        onMove = { uci -> app.launch { record.show(Core.recordMove(uci)) } },
        onTakeBack = { app.launch { record.show(Core.recordTakeback()) } },
        onEnd = { app.launch { record.end = Core.recordEnd() } },
        onSave = { result -> app.launch { record.save(result) } },
        onKeep = { record.end = null },
        onOpenGame = { id ->
            app.launch {
                record.forget()
                app.games.open(id)
            }
        },
        onBackToTrain = {
            record.forget()
            app.screen = Screen.TRAIN
        },
        onConnect = { Pegasus.connect(app.activity) },
        onBoardLine = { app.board.tapLine() },
    )
}
