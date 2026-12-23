package com.blunderprint.app.flow

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.blunderprint.app.CoachReview
import com.blunderprint.app.Core
import com.blunderprint.app.ProgressView
import com.blunderprint.app.ui.CoachReviewScreen
import com.blunderprint.app.ui.ProgressScreen

/** Progress, with the time control and range it shows (kept when it's left), and the coach's review to read. */
class ProgressFlow(private val app: AppFlow) {
    var view by mutableStateOf<ProgressView?>(null)
    private var timeControl = "all"
    private var range = 20
    var review by mutableStateOf<CoachReview?>(null)

    suspend fun reload() {
        view = Core.progressScreen(timeControl, range)
    }

    suspend fun showTimeControl(id: String) {
        timeControl = id
        reload()
    }

    suspend fun showRange(games: Int) {
        range = games
        reload()
    }

    /** Opens the coach's review: the latest one ("") or the one with [uid]. It shows a spinner until it's read. */
    suspend fun openReview(uid: String) {
        review = null
        app.screen = Screen.REVIEW
        review = Core.coachReview(uid)
    }
}

@Composable
fun ProgressScreens(app: AppFlow) {
    val progress = app.progress
    when (app.screen) {
        Screen.PROGRESS -> ProgressScreen(
            view = progress.view,
            onTimeControl = { id -> app.launch { progress.showTimeControl(id) } },
            onRange = { games -> app.launch { progress.showRange(games) } },
            onCoach = { app.launch { progress.openReview("") } },
            onMove = { id, ply -> app.launch { app.games.open(id, ply, Screen.PROGRESS) } },
            onPlayOut = { app.launch { app.own.open("playout", Screen.PROGRESS) } },
            onPlace = { app.open(it) },
        )
        Screen.REVIEW -> CoachReviewScreen(
            review = progress.review,
            onBack = { app.back() },
            onOlder = { uid -> app.launch { progress.openReview(uid) } },
        )
        else -> Unit
    }
}
