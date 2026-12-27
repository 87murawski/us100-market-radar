package pl.us100.marketradar

import okhttp3.CacheControl
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import java.net.URLEncoder
import java.security.MessageDigest
import java.time.Duration
import java.time.Instant
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale
import java.util.concurrent.TimeUnit

/**
 * Szybkie pobieranie najnowszych nagłówków RSS bezpośrednio na telefonie, gdy radar.json
 * z GitHub Actions ma opóźnienie. Pobiera tylko świeże wiadomości nowsze niż radar.json
 * i tłumaczy ich tytuły na język polski (darmowy endpoint bez kluczy API).
 */
object DirectNewsClient {
    private val FEEDS = listOf(
        "CNBC Markets" to "https://www.cnbc.com/id/20910258/device/rss/rss.html",
        "MarketWatch" to "https://feeds.content.dowjones.io/public/rss/mw_bulletins",
        "Yahoo NDX" to "https://finance.yahoo.com/rss/headline?s=%5ENDX",
    )

    private val RELEVANT = Regex(
        "(nasdaq|us100|s&p|dow|futures|wall street|fed|fomc|powell|cpi|inflation|pce|jobs|payroll|treasury|yield|tariff|nvidia|apple|microsoft|alphabet|google|amazon|meta|tesla|ai |chips|semiconductor|oil|iran|trump|economy|recession|rate)",
        RegexOption.IGNORE_CASE
    )

    private val MACRO_KW = Regex(
        "(fed|fomc|powell|cpi|inflation|pce|jobs|payroll|gdp|treasury|yield|tariff|rate|recession|economy|central bank)",
        RegexOption.IGNORE_CASE
    )

    private val BEARISH_KW = Regex(
        "(fall|falls|drop|drops|slump|sink|plunge|tumble|slide|selloff|sell-off|down|lower|fear|tariff|hotter|hike|hawkish|warning|cut outlook|miss)",
        RegexOption.IGNORE_CASE
    )

    private val BULLISH_KW = Regex(
        "(rally|rallies|surge|jump|gain|rise|rises|higher|record|beat|beats|cool|cooling|dovish|rate cut|rebound|bounce|climb)",
        RegexOption.IGNORE_CASE
    )

    private val ITEM_RE = Regex("<item\\b[^>]*>(.*?)</item>", setOf(RegexOption.DOT_MATCHES_ALL, RegexOption.IGNORE_CASE))
    private val TAG_TITLE = Regex("<title[^>]*>(.*?)</title>", setOf(RegexOption.DOT_MATCHES_ALL, RegexOption.IGNORE_CASE))
    private val TAG_LINK = Regex("<link[^>]*>(.*?)</link>", setOf(RegexOption.DOT_MATCHES_ALL, RegexOption.IGNORE_CASE))
    private val TAG_DATE = Regex("<pubDate[^>]*>(.*?)</pubDate>", setOf(RegexOption.DOT_MATCHES_ALL, RegexOption.IGNORE_CASE))

    private val client: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .connectTimeout(8, TimeUnit.SECONDS)
            .readTimeout(10, TimeUnit.SECONDS)
            .cache(null)
            .build()
    }

    data class RawEntry(
        val source: String,
        val title: String,
        val url: String,
        val publishedAt: Instant,
    )

    fun fetchNewerThan(since: Instant?, now: Instant = Instant.now(), maxItems: Int = 5): List<NewsItem> {
        val cutoff = listOfNotNull(since, now.minus(Duration.ofHours(3))).maxOrNull() ?: now.minus(Duration.ofHours(3))
        val raw = ArrayList<RawEntry>()
        for ((source, url) in FEEDS) {
            try {
                val req = Request.Builder()
                    .url(url)
                    .cacheControl(CacheControl.FORCE_NETWORK)
                    .header("User-Agent", "Mozilla/5.0 (Linux; Android 14)")
                    .build()
                client.newCall(req).execute().use { resp ->
                    if (!resp.isSuccessful) return@use
                    val xml = resp.body?.string() ?: return@use
                    raw.addAll(parseRss(source, xml, cutoff, now))
                }
            } catch (_: Exception) {
                // pojedynczy kanał może nie odpowiedzieć - pomijamy
            }
        }
        if (raw.isEmpty()) return emptyList()

        val seenUrls = HashSet<String>()
        val fresh = raw
            .sortedByDescending { it.publishedAt }
            .filter { e ->
                val key = normalizeUrl(e.url)
                seenUrls.add(key)
            }
            .take(maxItems)

        return fresh.map { e ->
            val titlePl = translateToPolish(e.title) ?: e.title
            val isMacro = MACRO_KW.containsMatchIn(e.title)
            val cat = if (isMacro) "MAKRO" else "RYNEK"
            val dir = when {
                BEARISH_KW.containsMatchIn(e.title) && !BULLISH_KW.containsMatchIn(e.title) -> "SPADKOWY"
                BULLISH_KW.containsMatchIn(e.title) && !BEARISH_KW.containsMatchIn(e.title) -> "WZROSTOWY"
                else -> "NEUTRALNY"
            }
            NewsItem(
                id = "live_" + shortHash(normalizeUrl(e.url) + "|" + e.title),
                titlePl = titlePl,
                summaryPl = "Wiadomość pobrana bezpośrednio na telefon (przed aktualizacją AI).",
                category = cat,
                impact = if (isMacro) 4 else 3,
                direction = dir,
                sentimentPl = sentimentLabel(null, dir),
                timePl = MarketSchedule.formatShortPl(e.publishedAt, now),
                source = "Bezpośrednio · " + e.source,
                url = e.url,
            )
        }
    }

    fun parseRss(source: String, xml: String, cutoff: Instant, now: Instant): List<RawEntry> {
        val out = ArrayList<RawEntry>()
        for (m in ITEM_RE.findAll(xml)) {
            val block = m.groupValues[1]
            val title = cleanXml(TAG_TITLE.find(block)?.groupValues?.get(1) ?: "")
            if (title.length < 12 || !RELEVANT.containsMatchIn(title)) continue
            val link = cleanXml(TAG_LINK.find(block)?.groupValues?.get(1) ?: "")
            val dateStr = cleanXml(TAG_DATE.find(block)?.groupValues?.get(1) ?: "")
            val pub = parseRfcDate(dateStr) ?: continue
            if (!pub.isAfter(cutoff) || pub.isAfter(now.plusSeconds(300))) continue
            out.add(RawEntry(source, title, link, pub))
        }
        return out
    }

    private fun translateToPolish(text: String): String? = try {
        val q = URLEncoder.encode(text, "UTF-8")
        val url = "https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=pl&dt=t&q=" + q
        val req = Request.Builder()
            .url(url)
            .header("User-Agent", "Mozilla/5.0 (Linux; Android 14)")
            .build()
        client.newCall(req).execute().use { resp ->
            if (!resp.isSuccessful) return null
            val body = resp.body?.string() ?: return null
            val root = JSONArray(body)
            val segs = root.optJSONArray(0) ?: return null
            val sb = StringBuilder()
            for (i in 0 until segs.length()) {
                val seg = segs.optJSONArray(i)?.optString(0) ?: continue
                sb.append(seg)
            }
            sb.toString().trim().ifEmpty { null }
        }
    } catch (_: Exception) {
        null
    }

    private fun parseRfcDate(s: String): Instant? {
        if (s.isBlank()) return null
        return try {
            ZonedDateTime.parse(s.trim(), DateTimeFormatter.RFC_1123_DATE_TIME).toInstant()
        } catch (_: Exception) {
            MarketSchedule.parseIsoInstant(s)
        }
    }

    private fun cleanXml(raw: String): String {
        var s = raw.trim()
        if (s.startsWith("<![CDATA[") && s.endsWith("]]>")) {
            s = s.substring(9, s.length - 3)
        }
        return s
            .replace("&amp;", "&")
            .replace("&quot;", "\"")
            .replace("&#39;", "'")
            .replace("&apos;", "'")
            .replace("&lt;", "<")
            .replace("&gt;", ">")
            .replace(Regex("<[^>]+>"), " ")
            .replace(Regex("\\s+"), " ")
            .trim()
    }

    fun normalizeUrl(url: String): String {
        val q = url.indexOf('?')
        val base = if (q >= 0) url.substring(0, q) else url
        return base.trim().lowercase(Locale.US).trimEnd('/')
    }

    private fun shortHash(s: String): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(s.toByteArray(Charsets.UTF_8))
        val sb = StringBuilder(16)
        for (i in 0 until 8) {
            sb.append(String.format(Locale.US, "%02x", digest[i]))
        }
        return sb.toString()
    }

    fun toJson(items: List<NewsItem>): String {
        val arr = JSONArray()
        for (it in items) {
            arr.put(JSONObject().apply {
                put("id", it.id)
                put("title_pl", it.titlePl)
                put("summary_pl", it.summaryPl)
                put("category", it.category)
                put("impact", it.impact)
                put("direction", it.direction)
                put("sentiment_pl", it.sentimentPl)
                put("time_pl", it.timePl)
                put("source", it.source)
                put("url", it.url)
            })
        }
        return arr.toString()
    }

    fun fromJson(json: String): List<NewsItem> = try {
        val arr = JSONArray(json)
        val out = ArrayList<NewsItem>(arr.length())
        for (i in 0 until arr.length()) {
            val n = arr.optJSONObject(i) ?: continue
            out.add(
                NewsItem(
                    id = n.optString("id"),
                    titlePl = n.optString("title_pl"),
                    summaryPl = n.optString("summary_pl"),
                    category = n.optString("category", "RYNEK"),
                    impact = n.optInt("impact", 3),
                    direction = n.optString("direction", "NEUTRALNY"),
                    sentimentPl = sentimentLabel(n.optString("sentiment_pl"), n.optString("direction", "NEUTRALNY")),
                    timePl = n.optString("time_pl"),
                    source = n.optString("source"),
                    url = n.optString("url"),
                )
            )
        }
        out
    } catch (_: Exception) {
        emptyList()
    }
}
