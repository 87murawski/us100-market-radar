package pl.us100.marketradar

import android.content.Context
import org.json.JSONObject

/**
 * Wiadomości usunięte przez użytkownika (przycisk X na widżecie lub w aplikacji).
 * Zapis w pamięci telefonu (SharedPreferences), więc przetrwa odświeżenie i restart telefonu.
 * Przechowujemy id -> czas usunięcia; wpisy starsze niż 45 dni są czyszczone
 * (historia na serwerze i tak trzyma tylko 30 dni).
 */
object DismissedNews {
    private const val KEY = "dismissed_news"
    private const val KEEP_MS = 45L * 24 * 3600 * 1000

    private fun prefs(context: Context) =
        context.applicationContext.getSharedPreferences(RadarRepository.PREFS, Context.MODE_PRIVATE)

    @Synchronized
    fun ids(context: Context): Set<String> {
        val raw = prefs(context).getString(KEY, null) ?: return emptySet()
        return try {
            val o = JSONObject(raw)
            val out = HashSet<String>()
            val it = o.keys()
            while (it.hasNext()) out.add(it.next())
            out
        } catch (_: Exception) {
            emptySet()
        }
    }

    @Synchronized
    fun dismiss(context: Context, id: String) {
        if (id.isBlank()) return
        val raw = prefs(context).getString(KEY, null)
        val o = try { if (raw != null) JSONObject(raw) else JSONObject() } catch (_: Exception) { JSONObject() }
        val now = System.currentTimeMillis()
        o.put(id, now)
        // sprzątanie starych wpisów
        val stale = ArrayList<String>()
        val it = o.keys()
        while (it.hasNext()) {
            val k = it.next()
            if (now - o.optLong(k, now) > KEEP_MS) stale.add(k)
        }
        stale.forEach { o.remove(it) }
        prefs(context).edit().putString(KEY, o.toString()).commit()
    }

    @Synchronized
    fun restore(context: Context, id: String) {
        val raw = prefs(context).getString(KEY, null) ?: return
        val o = try { JSONObject(raw) } catch (_: Exception) { return }
        o.remove(id)
        prefs(context).edit().putString(KEY, o.toString()).commit()
    }

    @Synchronized
    fun restoreAll(context: Context) {
        prefs(context).edit().remove(KEY).commit()
    }

    fun visible(context: Context, news: List<NewsItem>): List<NewsItem> {
        val d = ids(context)
        return if (d.isEmpty()) news else news.filter { it.id !in d }
    }
}
