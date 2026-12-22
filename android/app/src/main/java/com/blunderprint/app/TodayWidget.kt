package com.blunderprint.app

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.widget.RemoteViews
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

/**
 * The home-screen card: the drill cards due and today's tasks, from the Python core's widget view. A tap opens the app
 * on Today. The system updates it every 30 minutes; [refresh] asks for an update after a sync round or a drill answer,
 * and the date change at midnight updates it too. The core is read off the main thread, and the answer is pushed with
 * goAsync so the system waits for it.
 */
class TodayWidget : AppWidgetProvider() {
    override fun onUpdate(context: Context, manager: AppWidgetManager, ids: IntArray) {
        val pending = goAsync()
        scope.launch {
            try {
                val view = runCatching { Core.widgetView() }.getOrDefault(WidgetView())
                val views = RemoteViews(context.packageName, R.layout.widget_today)
                views.setTextViewText(R.id.widget_title, view.title.ifEmpty { context.getString(R.string.app_name) })
                views.setTextViewText(R.id.widget_cards, view.cards)
                views.setTextViewText(R.id.widget_tasks, view.tasks)
                views.setOnClickPendingIntent(R.id.widget_root, openToday(context))
                manager.updateAppWidget(ids, views)
            } finally {
                pending.finish()
            }
        }
    }

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_DATE_CHANGED) refresh(context) else super.onReceive(context, intent)
    }

    companion object {
        private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)

        /** Asks the system to redraw the card, when one is on the home screen. It only sends one broadcast. */
        fun refresh(context: Context) {
            val ids = AppWidgetManager.getInstance(context)
                .getAppWidgetIds(ComponentName(context, TodayWidget::class.java))
            if (ids.isEmpty()) return
            context.sendBroadcast(
                Intent(context, TodayWidget::class.java)
                    .setAction(AppWidgetManager.ACTION_APPWIDGET_UPDATE)
                    .putExtra(AppWidgetManager.EXTRA_APPWIDGET_IDS, ids),
            )
        }

        /** The tap on the card: the app opens on Today (see MainActivity's EXTRA_OPEN). */
        private fun openToday(context: Context): PendingIntent {
            val intent = Intent(context, MainActivity::class.java)
                .putExtra(MainActivity.EXTRA_OPEN, MainActivity.OPEN_TODAY)
                .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            return PendingIntent.getActivity(
                context,
                0,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
        }
    }
}
