package com.blunderprint.app

import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import java.util.concurrent.TimeUnit

/**
 * One background sync round. WorkManager runs it every 15 minutes while there's a network.
 * If the backend removed this phone, the rounds stop.
 */
class SyncWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        if (Core.state().connected) {
            val round = Core.syncRound()
            if (round.state == "removed") cancel(applicationContext)
            else if (round.newGames > 0) AnalysisWorker.scheduleIfEnabled(applicationContext)
        }
        // The home-screen card shows what the round may have changed.
        TodayWidget.refresh(applicationContext)
        // A failed round is not retried now: the next period tries again.
        return Result.success()
    }

    companion object {
        private const val PERIODIC = "sync"
        private const val SOON = "sync-soon"

        /** Runs a round every 15 minutes while there's a network. */
        fun schedule(context: Context) {
            val request = PeriodicWorkRequestBuilder<SyncWorker>(15, TimeUnit.MINUTES)
                .setConstraints(networkConstraints())
                .build()
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(PERIODIC, ExistingPeriodicWorkPolicy.KEEP, request)
        }

        /** Runs one round about 30 seconds from now. */
        fun soon(context: Context) {
            val request = OneTimeWorkRequestBuilder<SyncWorker>()
                .setInitialDelay(30, TimeUnit.SECONDS)
                .setConstraints(networkConstraints())
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork(SOON, ExistingWorkPolicy.REPLACE, request)
        }

        /** Stops both the periodic and the one-off rounds. */
        fun cancel(context: Context) {
            val workManager = WorkManager.getInstance(context)
            workManager.cancelUniqueWork(PERIODIC)
            workManager.cancelUniqueWork(SOON)
        }

        private fun networkConstraints(): Constraints =
            Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()
    }
}
