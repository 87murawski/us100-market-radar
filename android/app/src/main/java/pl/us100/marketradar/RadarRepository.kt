package pl.us100.marketradar

import android.content.Context
import okhttp3.OkHttpClient
import okhttp3.Request
import java.util.concurrent.TimeUnit

/**
 * Pobiera docs/radar.json z GitHub Pages i zapisuje kopię w pamięci telefonu,
 * żeby widżet mógł pokazać ostatnie dane także bez internetu.
 */
object RadarRepository {
    const val PREFS = "radar_prefs"
    const val KEY_URL = "feed_url"
    const val KEY_JSON = "cached_json"
    const val KEY_FETCHED_AT = "fetched_at"
    const val KEY_ERROR = "last_error"

    /** Domyślny adres - użytkownik wpisuje własny w Ustawieniach aplikacji. */
    const val DEFAULT_URL = "https://TWOJ-LOGIN.github.io/us100-market-radar/radar.json"

    private val client: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(20, TimeUnit.SECONDS)
            .build()
    }

    private fun prefs(context: Context) =
        context.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    fun getUrl(context: Context): String =
        prefs(context).getString(KEY_URL, DEFAULT_URL)?.trim().orEmpty().ifEmpty { DEFAULT_URL }

    fun setUrl(context: Context, url: String) {
        prefs(context).edit().putString(KEY_URL, url.trim()).apply()
    }

    fun isConfigured(context: Context): Boolean {
        val u = getUrl(context)
        return u.startsWith("http") && !u.contains("TWOJ-LOGIN")
    }

    fun cached(context: Context): RadarData? {
        val json = prefs(context).getString(KEY_JSON, null) ?: return null
        return try {
            RadarData.parse(json)
        } catch (e: Exception) {
            null
        }
    }

    fun lastError(context: Context): String? = prefs(context).getString(KEY_ERROR, null)

    /** Pobiera świeże dane. Przy błędzie zwraca ostatnie zapisane dane (jeśli są). */
    fun refresh(context: Context): Result<RadarData> {
        val url = getUrl(context)
        if (!isConfigured(context)) {
            val msg = "Ustaw adres radar.json w Ustawieniach aplikacji."
            prefs(context).edit().putString(KEY_ERROR, msg).apply()
            return cached(context)?.let { Result.success(it) } ?: Result.failure(IllegalStateException(msg))
        }
        return try {
            val sep = if (url.contains("?")) "&" else "?"
            val request = Request.Builder()
                .url(url + sep + "t=" + System.currentTimeMillis())
                .header("Cache-Control", "no-cache")
                .header("User-Agent", "US100MarketRadar/1.0 (Android)")
                .build()
            client.newCall(request).execute().use { resp ->
                if (!resp.isSuccessful) throw IllegalStateException("Serwer odpowiedział kodem " + resp.code)
                val body = resp.body?.string() ?: throw IllegalStateException("Pusta odpowiedź serwera")
                val data = RadarData.parse(body)
                prefs(context).edit()
                    .putString(KEY_JSON, body)
                    .putLong(KEY_FETCHED_AT, System.currentTimeMillis())
                    .remove(KEY_ERROR)
                    .apply()
                Result.success(data)
            }
        } catch (e: Exception) {
            val msg = "Nie udało się pobrać danych: " + (e.message ?: e.javaClass.simpleName)
            prefs(context).edit().putString(KEY_ERROR, msg).apply()
            val c = cached(context)
            if (c != null) Result.success(c) else Result.failure(e)
        }
    }
}
