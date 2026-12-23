package com.blunderprint.app.flow

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.blunderprint.app.Core
import com.blunderprint.app.ExerciseView
import com.blunderprint.app.Pegasus
import com.blunderprint.app.SetupView
import com.blunderprint.app.ui.ExerciseScreen
import com.blunderprint.app.ui.SetupScreen
import kotlinx.coroutines.delay

/** Solving a book's exercise, and setting its position up on the Pegasus. */
class ExerciseFlow(private val app: AppFlow) {
    var view by mutableStateOf<ExerciseView?>(null)
    var setup by mutableStateOf<SetupView?>(null)

    /** Opens the page's first open exercise. */
    suspend fun open(pageUid: String) {
        app.scan.end()
        view = Core.exerciseStart(pageUid, 0)
        app.screen = Screen.EXERCISE
    }

    /** A move, or another step that is written to the log. */
    fun answer(next: ExerciseView) {
        view = next
        app.answered()
    }

    /** Leaves an exercise: back to its book. */
    suspend fun leave() {
        val bookUid = view?.bookUid.orEmpty()
        view = null
        if (bookUid.isEmpty()) {
            app.screen = Screen.BOOKS
        } else {
            app.books.open(bookUid)
        }
    }

    // ---- the setup on the Pegasus

    /** Opens the setup of the open exercise: the first step's lights go to the board. */
    suspend fun openSetup() {
        showSetup(Core.setupStart(view?.uid.orEmpty()))
        app.screen = Screen.SETUP
    }

    fun showSetup(next: SetupView) {
        setup = next
        Pegasus.lights(next.leds)
    }

    /**
     * A button of the setup, by its id: "all" lights every target square, "screen" solves on the screen, and "connect"
     * connects the board (the no-board card).
     */
    suspend fun setupButton(id: String) {
        when (id) {
            "all" -> showSetup(Core.setupAll())
            "connect" -> Pegasus.connect(app.activity)
            "screen" -> leaveSetup()
            else -> Unit
        }
    }

    /** The position stands: the exercise opens after a moment, and its board then follows the Pegasus. */
    suspend fun finishSetup() {
        if (setup?.done == null) return
        delay(1500)
        if (app.screen == Screen.SETUP) {
            setup = null
            app.screen = Screen.EXERCISE
        }
    }

    /** Leaves the setup for the exercise: the setup stops and the lights go off. */
    suspend fun leaveSetup() {
        Core.setupStop()
        app.board.lightsOff()
        setup = null
        app.screen = Screen.EXERCISE
    }
}

@Composable
fun ExerciseScreens(app: AppFlow) {
    val exercises = app.exercises
    when (app.screen) {
        Screen.EXERCISE -> ExerciseScreen(
            view = exercises.view,
            boardKnown = app.board.status?.known == true,
            onSetup = { app.launch { exercises.openSetup() } },
            onBack = { app.back() },
            onMove = { uci -> app.launch { exercises.answer(Core.exerciseMove(uci)) } },
            onStep = { delta -> app.launch { exercises.view = Core.exerciseStep(delta) } },
            onMark = { right -> app.launch { exercises.answer(Core.exerciseMark(right)) } },
            onSkip = { app.launch { exercises.answer(Core.exerciseSkip()) } },
            onShow = { app.launch { exercises.view = Core.exerciseShow() } },
            onNext = { app.launch { exercises.answer(Core.exerciseNext()) } },
            onScan = { page -> app.scan.askForPhoto(page) },
            onBooks = {
                exercises.view = null
                app.screen = Screen.BOOKS
            },
        )
        Screen.SETUP -> SetupScreen(
            view = exercises.setup,
            boardLine = app.board.line,
            onBack = { app.back() },
            onButton = { id -> app.launch { exercises.setupButton(id) } },
            onBoardLine = { app.board.tapLine() },
        )
        else -> Unit
    }
}
