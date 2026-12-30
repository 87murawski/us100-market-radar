package pl.us100.marketradar

import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import org.json.JSONArray
import org.json.JSONObject
import java.time.DayOfWeek
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.ZonedDateTime

/**
 * Lokalne powiadomienia telefonu (niezależne od opóźnień GitHub Actions):
 * - ok. 15 minut przed ważnym wydarzeniem z kalendarza,
 * - w dni sesyjne o 15:15 czasu polskiego: podsumowanie przed otwarciem USA.
 * Alarmy są ustawiane ponownie po pobraniu danych, restarcie telefonu i zmianie czasu.
 */
object CalendarScheduler {
    const val CHANNEL = "us100_alerts"
    private const val KEY_ALARMS = "scheduled_alarms"
    private const val KEY_SENT = "local_sent"
    private const val KEY_LOCAL = "local_alerts_enabled"
    private val WARSAW: ZoneId = ZoneId.of("Europe/Warsaw")

    private val HOLIDAYS = setOf(
        "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19",
        "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
        "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18",
        "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
        "2028-01-17", "2028-02-21", "2028-04-14", "2028-05-29", "2028-06-19", "2028-07-04",
        "2028-09-04", "2028-11-23", "2028-12-25",
    )

    private fun prefs(context: Context) =
        context.applicationContext.getSharedPreferences(RadarRepository.PREFS, Context.MODE_PRIVATE)

    /** Lokalne powiadomienia telefonu są domyślnie WYŁĄCZONE: alerty 15:15 i przypomnienia przychodzą przez ntfy. */
    fun localAlertsEnabled(context: Context): Boolean =
        prefs(context).getBoolean(KEY_LOCAL, false)

    fun setLocalAlertsEnabled(context: Context, enabled: Boolean) {
        prefs(context).edit().putBoolean(KEY_LOCAL, enabled).apply()
        reschedule(context)
    }

    fun notificationsEnabled(context: Context): Boolean {
        if (Build.VERSION.SDK_INT >= 33 &&
            context.checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return false
        return NotificationManagerCompat.from(context).areNotificationsEnabled()
    }

    fun ensureChannel(context: Context) {
        if (Build.VERSION.SDK_INT >= 26) {
            val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            val ch = NotificationChannel(CHANNEL, "US100 – kalendarz i podsumowanie", NotificationManager.IMPORTANCE_HIGH)
            ch.description = "Przypomnienia przed danymi makro i podsumowanie o 15:15"
            nm.createNotificationChannel(ch)
        }
    }

    fun isTradingDay(d: LocalDate): Boolean {
        if (d.dayOfWeek == DayOfWeek.SATURDAY || d.dayOfWeek == DayOfWeek.SUNDAY) return false
        return d.toString() !in HOLIDAYS
    }

    private fun pending(context: Context, code: Int, payload: JSONObject): PendingIntent {
        val intent = Intent(context, AlertReceiver::class.java)
        intent.action = "pl.us100.marketradar.ALERT." + code
        intent.putExtra("payload", payload.toString())
        return PendingIntent.getBroadcast(
            context, code, intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
    }

    private fun setAlarm(context: Context, atMillis: Long, pi: PendingIntent) {
        val am = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
        try {
            if (Build.VERSION.SDK_INT < 31 || am.canScheduleExactAlarms()) {
                am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, atMillis, pi)
            } else {
                am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, atMillis, pi)
            }
        } catch (_: SecurityException) {
            am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, atMillis, pi)
        }
    }

    @Synchronized
    fun reschedule(context: Context) {
        val ctx = context.applicationContext
        ensureChannel(ctx)
        val am = ctx.getSystemService(Context.ALARM_SERVICE) as AlarmManager
        // anuluj poprzednio ustawione alarmy
        val prev = prefs(ctx).getString(KEY_ALARMS, null)
        if (prev != null) {
            try {
                val arr = JSONArray(prev)
                for (i in 0 until arr.length()) {
                    val code = arr.optInt(i)
                    am.cancel(pending(ctx, code, JSONObject()))
                }
            } catch (_: Exception) {
            }
        }
        val codes = JSONArray()
        if (!localAlertsEnabled(ctx)) {
            // wyłączone: anulowano poprzednie alarmy powyżej, nie ustawiamy nowych
            prefs(ctx).edit().putString(KEY_ALARMS, codes.toString()).apply()
            return
        }
        val now = System.currentTimeMillis()
        val horizon = now + 7L * 24 * 3600 * 1000

        val cal = RadarRepository.cachedCalendar(ctx)
        if (cal != null) {
            for (ev in cal.events) {
                if (!ev.reminder) continue
                val t = try { Instant.parse(ev.timeUtc.let { if (it.endsWith("Z") || it.contains("+")) it else it + "Z" }).toEpochMilli() } catch (_: Exception) { continue }
                val at = t - 15 * 60 * 1000
                if (at <= now || at > horizon) continue
                if (alreadySent(ctx, "r_" + ev.id)) continue
                val code = ("r_" + ev.id).hashCode()
                val payload = JSONObject()
                    .put("kind", "reminder")
                    .put("id", ev.id)
                    .put("title", ev.titlePl)
                    .put("hour", ev.hourPl)
                    .put("date", ev.datePl)
                    .put("event_at", t)
                setAlarm(ctx, at, pending(ctx, code, payload))
                codes.put(code)
            }
        }

        // podsumowanie 15:15 PL – najbliższe 7 dni sesyjnych
        var day = ZonedDateTime.now(WARSAW).toLocalDate()
        for (i in 0..7) {
            val d = day.plusDays(i.toLong())
            if (!isTradingDay(d)) continue
            val at = d.atTime(15, 15).atZone(WARSAW).toInstant().toEpochMilli()
            if (at <= now || at > horizon) continue
            if (alreadySent(ctx, "s_" + d)) continue
            val code = ("s_" + d).hashCode()
            val payload = JSONObject().put("kind", "summary").put("id", d.toString())
            setAlarm(ctx, at, pending(ctx, code, payload))
            codes.put(code)
        }
        prefs(ctx).edit().putString(KEY_ALARMS, codes.toString()).apply()
    }

    fun alreadySent(context: Context, key: String): Boolean {
        val raw = prefs(context).getString(KEY_SENT, null) ?: return false
        return try { JSONObject(raw).has(key) } catch (_: Exception) { false }
    }

    @Synchronized
    fun markSent(context: Context, key: String) {
        val raw = prefs(context).getString(KEY_SENT, null)
        val o = try { if (raw != null) JSONObject(raw) else JSONObject() } catch (_: Exception) { JSONObject() }
        o.put(key, System.currentTimeMillis())
        val cutoff = System.currentTimeMillis() - 14L * 24 * 3600 * 1000
        val stale = ArrayList<String>()
        val it = o.keys()
        while (it.hasNext()) {
            val k = it.next()
            if (o.optLong(k, 0) < cutoff) stale.add(k)
        }
        stale.forEach { o.remove(it) }
        prefs(context).edit().putString(KEY_SENT, o.toString()).commit()
    }

    fun show(context: Context, title: String, body: String, id: Int) {
        if (!localAlertsEnabled(context)) return
        if (!notificationsEnabled(context)) return
        ensureChannel(context)
        val open = PendingIntent.getActivity(
            context, 0, Intent(context, MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val n = NotificationCompat.Builder(context, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_popup_reminder)
            .setContentTitle(title)
            .setContentText(body.lineSequence().firstOrNull() ?: "")
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .setContentIntent(open)
            .build()
        try {
            NotificationManagerCompat.from(context).notify(id, n)
        } catch (_: SecurityException) {
        }
    }

    fun summaryBody(data: RadarData?): String {
        if (data == null) return "Otwórz aplikację, aby pobrać najnowsze dane."
        val sb = StringBuilder()
        val trendSource = when {
            data.trendBasis.contains("^NDX") -> "^NDX"
            data.trendBasis.contains("QQQ") -> "QQQ"
            data.trendBasis.contains("NQ=F") -> "NQ=F"
            else -> "źródło w analizie"
        }
        val priceSource = when {
            data.priceLabel.contains("^NDX") -> "^NDX"
            data.priceLabel.contains("NQ=F") -> "NQ=F"
            else -> "US100"
        }
        sb.append("Tendencja 15m (").append(trendSource).append(", nie XTB): ").append(data.trendStatus)
        if (data.trendDetail.isNotBlank()) sb.append(" (").append(data.trendDetail).append(")")
        sb.append("\nCena ").append(priceSource).append(" (nie XTB): ").append(data.pricePl).append(" (").append(data.changePl).append(")")
        val news = data.news.take(3)
        if (news.isNotEmpty()) {
            sb.append("\n\nNajważniejsze wiadomości:")
            for (n in news) {
                sb.append("\n• ").append(n.titlePl).append(" [").append(n.sentimentPl.lowercase()).append("]")
            }
        }
        if (data.healthStatus == "error" || data.healthStatus == "warning") {
            sb.append("\n\n").append(data.healthMessagePl)
        }
        if (data.analysisPl.isNotBlank()) sb.append("\n\n").append(data.analysisPl)
        return sb.toString()
    }
}
