package com.blunderprint.app.flow

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.blunderprint.app.Core
import com.blunderprint.app.PlanView
import com.blunderprint.app.TaskAction
import com.blunderprint.app.Today
import com.blunderprint.app.ui.PlanScreen
import com.blunderprint.app.ui.TodayScreen

/** Today and the Plan: the day's tasks and the week's. */
class DayFlow(private val app: AppFlow) {
    var today by mutableStateOf<Today?>(null)
    var plan by mutableStateOf<PlanView?>(null)

    suspend fun loadToday() {
        today = Core.today()
    }

    suspend fun loadPlan() {
        plan = Core.planScreen()
    }

    suspend fun tick(id: Int, done: Boolean) {
        today = Core.tick(id, done)
        app.answered()
    }

    /** The button of a task that starts something: Play, the game, or an exercise on it. */
    fun start(action: TaskAction) {
        when (action.kind) {
            "play" -> app.play.open(Screen.TODAY)
            "game" -> app.launch { app.games.open(action.gameId, back = Screen.TODAY) }
            else -> app.launch { app.own.open(action.kind, Screen.TODAY, action.gameId) }
        }
    }

    /** A change made in the Plan: it shows, and a sync follows soon. */
    suspend fun changePlan(change: suspend () -> PlanView) {
        plan = change()
        app.answered()
    }
}

@Composable
fun DayScreens(app: AppFlow) {
    val day = app.day
    when (app.screen) {
        Screen.TODAY -> TodayScreen(
            today = day.today,
            onTick = { id, done -> app.launch { day.tick(id, done) } },
            onSettings = { app.screen = Screen.SYNC },
            onStartTraining = { app.launch { app.train.startTraining() } },
            onBestMove = { best -> app.launch { app.games.open(best.gameId, best.at, Screen.TODAY) } },
            onPick = { pick -> app.launch { app.own.open(pick.kind, Screen.TODAY, pick.gameId) } },
            onAction = { action -> day.start(action) },
            onPlace = { app.open(it) },
        )
        Screen.PLAN -> PlanScreen(
            plan = day.plan,
            onFocus = { action -> app.launch { app.train.startFocus(action) } },
            onTick = { id, date, done -> app.launch { day.changePlan { Core.planTick(id, date, done) } } },
            onDaily = { on -> app.launch { day.changePlan { Core.planDaily(on) } } },
            onMilestone = { id, done -> app.launch { day.changePlan { Core.planMilestone(id, done) } } },
            onPlace = { app.open(it) },
        )
        else -> Unit
    }
}
