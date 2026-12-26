package pl.us100.marketradar

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import org.json.JSONObject
import java.time.Instant
import java.time.OffsetDateTime
import kotlin.concurrent.thread

class AlertReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val raw = intent.getStringExtra("payload") ?: return
        val p = try { JSONObject(raw) } catch (_: Exception) { return }
        val kind = p.optString("kind")
        val app = context.applicationContext
        if (!CalendarScheduler.localAlertsEnabled(app)) return
        if (kind == "reminder") {
            val id = p.optString("id")
            val key = "r_" + id
            if (CalendarScheduler.alreadySent(app, key)) return
            val eventAt = p.optLong("event_at", 0L)
            // jeśli alarm przyszedł po publikacji, nie pokazuj nieaktualnego przypomnienia
            if (eventAt > 0 && System.currentTimeMillis() > eventAt + 2 * 60 * 1000) return
            val mins = if (eventAt > 0) Math.max(0, Math.round((eventAt - System.currentTimeMillis()) / 60000.0)).toInt() else 15
            val title = "US100: za " + mins + " min – " + p.optString("title")
            val body = p.optString("title") + "\nPublikacja: " + p.optString("date") + ", " + p.optString("hour") + " (czas PL)"
            CalendarScheduler.show(app, title, body, key.hashCode())
            CalendarScheduler.markSent(app, key)
            return
        }
        if (kind == "summary") {
            val key = "s_" + p.optString("id")
            if (CalendarScheduler.alreadySent(app, key)) return
            val pending = goAsync()
            thread {
                try {
                    val data = RadarRepository.refresh(app).getOrNull() ?: RadarRepository.cached(app)
                    CalendarScheduler.show(app, "US100 przed otwarciem USA · 15:15", CalendarScheduler.summaryBody(data), key.hashCode())
                    CalendarScheduler.markSent(app, key)
                } finally {
                    pending.finish()
                }
            }
        }
    }
}

/** Po restarcie telefonu, aktualizacji aplikacji lub zmianie czasu ustaw alarmy ponownie. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        try {
            // gdy lokalne alerty są wyłączone, reschedule tylko anuluje stare alarmy
            CalendarScheduler.reschedule(context.applicationContext)
        } catch (_: Exception) {
        }
    }
}
