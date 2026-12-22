package com.blunderprint.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.content.pm.ApplicationInfo
import android.os.Build
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import java.util.concurrent.TimeUnit

/**
 * Analysis on the phone: the games no device has analysed yet, with the phone's own Stockfish. It runs only while the
 * phone charges and its battery isn't low, with a notification while it works. Stops when unplugged.
 */
class AnalysisWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val context = applicationContext
        if (!Core.analysisSettings().enabled) return Result.success()
        val ids = Core.analysisPending(graceMinutes(context))
        if (ids.isEmpty()) {
            Core.analysisFinish(0, 0)
            return Result.success()
        }
        // No foreground service: Android doesn't let one start from the background (Android 12 and later). A worker
        // has about ten minutes, so it stops after BUDGET_MS and queues the rest; the notification is a plain one.
        val started = System.currentTimeMillis()
        val progress = Core.AnalysisProgress({ text -> showProgress(context, text) }, { isStopped })
        var analysed = 0
        var skipped = 0
        var more = false
        showProgress(context, "")
        for ((i, id) in ids.withIndex()) {
            if (System.currentTimeMillis() - started > BUDGET_MS) {
                more = true
                break
            }
            // The game's analysis runs on its own thread; the sync rounds and the save on the app's main Python one.
            val run = Core.analysisGame(id, i + 1, ids.size, progress)
            if (run.stopped || run.engineFailed || isStopped) break
            if (!run.ok) {
                skipped++
                continue
            }
            val connected = Core.state().connected
            if (connected) Core.syncRound()  // what the other devices did meanwhile comes in first
            if (Core.analysisSave(id)) {
                analysed++
                if (connected) Core.syncRound()  // the new analysis goes out
            } else {
                skipped++  // another device analysed it meanwhile: its analysis stands
            }
        }
        Core.analysisFinish(analysed, skipped)
        hideProgress(context)
        if (more && !isStopped) continueLater(context)
        // A failed or stopped run is not retried now: the next hour, or the next time it charges, tries again.
        return Result.success()
    }

    companion object {
        private const val PERIODIC = "analysis"
        private const val NOW = "analysis-now"
        private const val MORE = "analysis-more"
        private const val BUDGET_MS = 8 * 60 * 1000L

        /** The games left after a run's time was up: one more run, still only while charging. */
        private fun continueLater(context: Context) {
            val more = OneTimeWorkRequestBuilder<AnalysisWorker>().setConstraints(constraints()).build()
            WorkManager.getInstance(context).enqueueUniqueWork(MORE, ExistingWorkPolicy.REPLACE, more)
        }

        private fun hideProgress(context: Context) {
            context.getSystemService(NotificationManager::class.java).cancel(NOTIFICATION)
        }
        private const val CHANNEL = "analysis"
        private const val NOTIFICATION = 4101

        /** Runs the analysis every hour, and once now, while the phone charges. */
        fun schedule(context: Context) {
            val workManager = WorkManager.getInstance(context)
            val periodic = PeriodicWorkRequestBuilder<AnalysisWorker>(1, TimeUnit.HOURS)
                .setConstraints(constraints())
                .build()
            workManager.enqueueUniquePeriodicWork(PERIODIC, ExistingPeriodicWorkPolicy.KEEP, periodic)
            val now = OneTimeWorkRequestBuilder<AnalysisWorker>()
                .setConstraints(constraints())
                .build()
            workManager.enqueueUniqueWork(NOW, ExistingWorkPolicy.KEEP, now)
        }

        /** Schedules the analysis only when the Analysis switch is on. */
        suspend fun scheduleIfEnabled(context: Context) {
            if (Core.analysisSettings().enabled) schedule(context)
        }

        /** Stops both the periodic and the one-off analysis. */
        fun cancel(context: Context) {
            val workManager = WorkManager.getInstance(context)
            workManager.cancelUniqueWork(PERIODIC)
            workManager.cancelUniqueWork(NOW)
            workManager.cancelUniqueWork(MORE)
        }

        private fun constraints(): Constraints = Constraints.Builder()
            .setRequiresCharging(true)
            .setRequiresBatteryNotLow(true)
            .build()

        /** The grace period in minutes: an hour, or in a debug build the system property debug.blunderprint.grace. */
        private fun graceMinutes(context: Context): Int {
            val debuggable = (context.applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE) != 0
            if (!debuggable) return 60
            return runCatching {
                Runtime.getRuntime().exec(arrayOf("getprop", "debug.blunderprint.grace"))
                    .inputStream.bufferedReader().use { it.readText().trim().toIntOrNull() }
            }.getOrNull() ?: 60
        }

        /** Shows or updates the run's notification with [text] as its progress line (nothing without the permission). */
        private fun showProgress(context: Context, text: String) {
            val manager = context.getSystemService(NotificationManager::class.java)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU && !manager.areNotificationsEnabled()) return
            manager.notify(NOTIFICATION, notification(context, text))
        }

        private fun notification(context: Context, text: String): Notification {
            val manager = context.getSystemService(NotificationManager::class.java)
            manager.createNotificationChannel(
                NotificationChannel(CHANNEL, "Analysis", NotificationManager.IMPORTANCE_LOW),
            )
            return Notification.Builder(context, CHANNEL)
                .setSmallIcon(R.drawable.ic_games)
                .setContentTitle("Analysing your games")
                .setContentText(text)
                .setOngoing(true)
                .build()
        }
    }
}
