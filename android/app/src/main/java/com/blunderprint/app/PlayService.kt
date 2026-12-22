package com.blunderprint.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * A Lichess game with the screen off: a foreground service (connected device) that keeps the game's clocks in a
 * notification while the game goes on. It starts with a game and stops itself when the game is over or gone.
 * Python runs the game; this service only reads its view every second.
 */
class PlayService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private var watch: Job? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        try {
            val first = notification("Lichess game", "")
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                startForeground(NOTIFICATION, first, ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE)
            } else {
                startForeground(NOTIFICATION, first)
            }
        } catch (e: RuntimeException) {
            // The system refused the foreground start (for example, the app wasn't in front): no game is watched.
            stopSelf()
            return START_NOT_STICKY
        }
        if (watch?.isActive != true) watch = scope.launch { watchGame() }
        return START_NOT_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }

    /** Reads the game's view every second, shows its notification, and stops the service when the game is over. */
    private suspend fun watchGame() {
        while (true) {
            val view = Core.playView()
            if (view.state != "waiting" && view.state != "playing") break
            view.notification?.let { notice ->
                getSystemService(NotificationManager::class.java)
                    .notify(NOTIFICATION, notification(notice.title, notice.text))
            }
            delay(1000)
        }
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    /** The game's notification: its title and text, and a tap opens the app on Play. */
    private fun notification(title: String, text: String): Notification {
        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(
            NotificationChannel(CHANNEL, "Lichess game", NotificationManager.IMPORTANCE_LOW),
        )
        val open = PendingIntent.getActivity(
            this,
            0,
            Intent(this, MainActivity::class.java)
                .putExtra(MainActivity.EXTRA_OPEN, MainActivity.OPEN_PLAY)
                .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        return Notification.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_games)
            .setContentTitle(title)
            .setContentText(text)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setContentIntent(open)
            .build()
    }

    companion object {
        private const val CHANNEL = "lichess-game"
        private const val NOTIFICATION = 4102

        /** Starts the service for a game that has begun. The app must be in front (Android starts it from the screen). */
        fun start(context: Context) {
            context.startForegroundService(Intent(context, PlayService::class.java))
        }
    }
}
