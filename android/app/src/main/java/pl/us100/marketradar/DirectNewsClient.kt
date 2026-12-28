package pl.us100.marketradar

import android.content.Context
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
import java.util.concurrent.Callable
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/**
 * Wersja 1.6: telefon sam pobiera najnowsze nagłówki RSS z kilku aktualnych źródeł przy otwarciu aplikacji,
 * po naciśnięciu „Odśwież”, przy odświeżaniu co 3 min w otwartej aplikacji i przy ręcznym odświeżeniu widżetu.
 * Kanały są pobierane równolegle z krótkimi limitami czasu, więc wolny kanał nie blokuje reszty.
 * Tytuły są tłumaczone na polski (z pamięcią podręczną), a wpływ i etykieta KORZYSTNA/NIEKORZYSTNA/NEUTRALNA
 * wynikają ze słów kluczowych. Nie wymaga żadnych kluczy API.
 */
object DirectNewsClient {
    /** Źródła sprawdzone 28.12.2026 ok. 11:41 (czas PL) klientem z nagłówkiem telefonu z Androidem. */
    val FEEDS = listOf(
        "FinancialJuice" to "https://www.financialjuice.com/feed.ashx?xy=rss",
        "CNBC Top News" to "https://www.cnbc.com/id/100003114/device/rss/rss.html",
        "Investing.com Economy" to "https://www.investing.com/rss/news_14.rss",
        "Investing.com Stocks" to "https://www.investing.com/rss/news_25.rss",
        "Google News Nasdaq" to "https://news.google.com/rss/search?q=(%22Nasdaq%20100%22%20OR%20%22stock%20futures%22%20OR%20%22Wall%20Street%22%20OR%20%22S%26P%20500%22)%20when%3A1d&hl=en-US&gl=US&ceid=US:en",
        "Google News Fed" to "https://news.google.com/rss/search?q=%22Federal%20Reserve%22%20OR%20inflation%20OR%20%22Wall%20Street%22%20when%3A1d&hl=en-US&gl=US&ceid=US:en",
        "Google News Big Tech" to "https://news.google.com/rss/search?q=(Nvidia%20OR%20Apple%20OR%20Microsoft)%20(shares%20OR%20stocks%20OR%20chips)%20when%3A1d&hl=en-US&gl=US&ceid=US:en",
        "Google News Geopolityka" to "https://news.google.com/rss/search?q=(stocks%20OR%20markets%20OR%20futures)%20(tariffs%20OR%20sanctions%20OR%20attack%20OR%20war%20OR%20strike)%20when%3A1d&hl=en-US&gl=US&ceid=US:en",
    )

    private const val UA = "Mozilla/5.0 (Linux; Android 14; Mobile) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36"
    private const val KEY_TR_CACHE = "direct_news_translation_cache"
    private const val MAX_AGE_H = 20L
    private const val MAX_TRANSLATIONS_PER_REFRESH = 14

    private val RELEVANT = Regex(
        "(\\bnasdaq\\b|\\bndx\\b|us100|s&p|\\bdow\\b|futures|wall street|stocks?\\b|equit|\\bfed\\b|federal reserve|fomc|powell|warsh|\\bcpi\\b|inflation|\\bpce\\b|jobs|payroll|treasury|yield|tariffs?|nvidia|apple|microsoft|alphabet|google|amazon|\\bmeta\\b|tesla|\\bai\\b|chips?\\b|semiconductor|\\boil\\b|iran|trump|economy|economic|recession|rates?\\b|strike|attack|\\bwar\\b|sanction|cuba|china|export|military|missile|geopolit|shutdown|default|peace|ceasefire|truce|talks|rubio|press conference|briefing|payrolls?|jobless|retail sales|\bgdp\b|\bpmi\b|\bism\b)",
        RegexOption.IGNORE_CASE
    )

    private val NOISE = Regex(
        "(\\brecipe|horoscope|celebrity|\\bnfl\\b|\\bnba\\b|movie|travel|credit card|best savings|personal finance|retirement|holiday decor|family home|christmas present|real estate|lottery)",
        RegexOption.IGNORE_CASE
    )

    private val EVERGREEN = Regex(
        "(if an? (\\w+ ){0,3}crash|history says|history on (their|its) side|usually costs|according to history|\\bstocks? to (buy|watch|own)|\\b\\d+ (\\w+ ){0,3}stocks\\b|best \\d+ stocks|reasons to buy|should you buy|better buy|is .* a buy|prediction:|could double|could surge|could soar|investment opportunity|what a \\$|here.s (why|what)|in \\d+ years|by the end of|motley fool|zacks|simply wall|analysts? (think|believe)|price target|how the world.s super rich|why is .* stock (sliding|moving|falling|rising)|\\?$)",
        RegexOption.IGNORE_CASE
    )

    private val GEO_PAT = Regex(
        "(\\bstrikes?\\b|\\bstruck\\b|attacks?\\b|attacked|\\bwar\\b|invasion|missiles?|airstrikes?|military|sanctions?|retaliat|escalat|blockade|geopolit|cuba|iran|venezuela|taiwan)",
        RegexOption.IGNORE_CASE
    )

    private val POLICY_PAT = Regex(
        "(tariffs?|export (curbs?|controls?|restrictions?|ban)|chip (curbs?|export|ban|restrictions?)|curbs?\\b|trade war|trade deal)",
        RegexOption.IGNORE_CASE
    )

    private val MACRO_KW = Regex(
        "(\\bfed\\b|federal reserve|fomc|powell|warsh|interest rates?|rate (cut|hike)s?|\\bcpi\\b|inflation|\\bpce\\b|payrolls?|jobs report|unemployment|jobless|\\bgdp\\b|\\bpmi\\b|retail sales|treasury|yields?|economy|economic|central bank)",
        RegexOption.IGNORE_CASE
    )

    private val MARKET_MOVE = Regex(
        "(futures|nasdaq|s&p|\\bdow\\b|stocks?\\b|wall street|shares|market)",
        RegexOption.IGNORE_CASE
    )

    private val MEGACAP = Regex(
        "(\\bnvidia\\b|\\bapple\\b|\\bmicrosoft\\b|\\balphabet\\b|\\bgoogle\\b|\\bamazon\\b|\\bmeta\\b|\\btesla\\b|\\bbroadcom\\b|\\bamd\\b|\\bmicron\\b)",
        RegexOption.IGNORE_CASE
    )

    private val BEARISH_KW = Regex(
        "(\\bfall|\\bdrop|slump|\\bsink|plunge|tumble|\\bslide|sliding|selloff|sell-off|sell off|lower|fears?\\b|worries|worry|jitters|tariffs?|curbs?\\b|restrictions?|hotter|\\bhike|hawkish|warning|warns|miss(es)?\\b|strikes?\\b|struck|attacks?\\b|\\bwar\\b|sanctions?|escalat|retaliat|blockade|crash(es)?\\b|rout\\b|unsettle|losses|lose|losing|weigh)",
        RegexOption.IGNORE_CASE
    )

    private val BULLISH_KW = Regex(
        "(rally|rallies|\\bsurge|\\bjump|\\bgains?\\b|\\brise|rising|higher|record high|all-time high|\\bbeats?\\b|cool(s|ing)?\\b|dovish|rate cuts?|cuts rates|rebound|bounce|climb|ceasefire|truce|deal reached|optimism)",
        RegexOption.IGNORE_CASE
    )

    private val ITEM_RE = Regex("<item\\b[^>]*>(.*?)</item>", setOf(RegexOption.DOT_MATCHES_ALL, RegexOption.IGNORE_CASE))
    private val TAG_TITLE = Regex("<title[^>]*>(.*?)</title>", setOf(RegexOption.DOT_MATCHES_ALL, RegexOption.IGNORE_CASE))
    private val TAG_LINK = Regex("<link[^>]*>(.*?)</link>", setOf(RegexOption.DOT_MATCHES_ALL, RegexOption.IGNORE_CASE))
    private val TAG_DATE = Regex("<pubDate[^>]*>(.*?)</pubDate>", setOf(RegexOption.DOT_MATCHES_ALL, RegexOption.IGNORE_CASE))

    private val client: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .connectTimeout(4, TimeUnit.SECONDS)
            .readTimeout(5, TimeUnit.SECONDS)
            .callTimeout(6, TimeUnit.SECONDS)
            .cache(null)
            .build()
    }

    private val translateClient: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .connectTimeout(3, TimeUnit.SECONDS)
            .readTimeout(4, TimeUnit.SECONDS)
            .callTimeout(4, TimeUnit.SECONDS)
            .cache(null)
            .build()
    }

    data class RawEntry(
        val source: String,
        val title: String,
        val url: String,
        val publishedAt: Instant,
    )

    data class FetchResult(
        val items: List<NewsItem>,
        val okFeeds: Int,
        val failedFeeds: List<String>,
    )

    /** Pobiera wszystkie kanały równolegle (maks. ok. 7 s), scala, usuwa duplikaty i sortuje od najnowszych. */
    fun fetchLatest(context: Context?, now: Instant = Instant.now(), maxItems: Int = 25): FetchResult {
        val cutoff = now.minus(Duration.ofHours(MAX_AGE_H))
        val pool = Executors.newFixedThreadPool(FEEDS.size)
        val raw = ArrayList<RawEntry>()
        val failed = ArrayList<String>()
        var ok = 0
        try {
            val tasks = FEEDS.map { (source, url) ->
                Callable {
                    val req = Request.Builder()
                        .url(url)
                        .cacheControl(CacheControl.FORCE_NETWORK)
                        .header("User-Agent", UA)
                        .header("Accept", "application/rss+xml, application/xml, text/xml, */*")
                        .build()
                    client.newCall(req).execute().use { resp ->
                        if (!resp.isSuccessful) throw IllegalStateException("HTTP " + resp.code)
                        val xml = resp.body?.string() ?: ""
                        parseRss(source, xml, cutoff, now)
                    }
                }
            }
            val futures = pool.invokeAll(tasks, 7, TimeUnit.SECONDS)
            for (i in futures.indices) {
                val f = futures[i]
                try {
                    if (f.isCancelled) {
                        failed.add(FEEDS[i].first)
                    } else {
                        raw.addAll(f.get())
                        ok++
                    }
                } catch (_: Exception) {
                    failed.add(FEEDS[i].first)
                }
            }
        } finally {
            pool.shutdownNow()
        }

        // wersja 1.6.1: podobne nagłówki o tym samym wydarzeniu z różnych redakcji -> jeden reprezentant (najwyższy wpływ)
        // wersja 1.8: tylko wiadomości, które realnie mogą poruszyć US100
        val exact = dedupe(raw.sortedByDescending { it.publishedAt }).filter { NewsRelevance.isRelevant(it.title) }
        val deduped = NewsTextTools.cluster(
            exact.map { NewsTextTools.Candidate(it, it.title, it.publishedAt.toEpochMilli(), score(it.title).impact) }
        ).take(maxItems)
        val cache = loadTranslationCache(context)
        var translatedNow = 0
        val out = ArrayList<NewsItem>()
        val translateDeadline = System.currentTimeMillis() + 9_000L
        for (e in deduped) {
            var titlePl = cache[e.title]
            if (titlePl == null && translatedNow < MAX_TRANSLATIONS_PER_REFRESH && System.currentTimeMillis() < translateDeadline) {
                translatedNow++
                titlePl = translateToPolish(e.title)
                if (titlePl != null) cache[e.title] = titlePl
            }
            out.add(toNewsItem(e, titlePl?.let { NewsTextTools.fixMarketTranslation(e.title, NewsTextTools.fixPolishStrike(e.title, it)) } ?: e.title, now))
        }
        if (context != null) saveTranslationCache(context, cache, deduped.map { it.title })
        return FetchResult(out, ok, failed)
    }

    /** Zachowane dla zgodności: pobiera i zwraca tylko listę. */
    fun fetchNewerThan(since: Instant?, now: Instant = Instant.now(), maxItems: Int = 5): List<NewsItem> =
        fetchLatest(null, now, maxOf(maxItems, 25)).items
            .filter { since == null || (it.publishedAtMs ?: 0L) > since.toEpochMilli() }
            .take(maxItems)

    fun toNewsItem(e: RawEntry, titlePl: String, now: Instant): NewsItem {
        val s = score(e.title)
        return NewsItem(
            id = "live_" + shortHash(normTitle(e.title).ifEmpty { normalizeUrl(e.url) }),
            titlePl = titlePl,
            summaryPl = "Pobrane bezpośrednio na telefon · ocena wg słów kluczowych.",
            category = s.category,
            impact = s.impact,
            direction = s.direction,
            sentimentPl = sentimentLabel(null, s.direction),
            timePl = MarketSchedule.formatShortPl(e.publishedAt, now),
            source = "Telefon · " + e.source,
            url = e.url,
            publishedAtMs = e.publishedAt.toEpochMilli(),
            titleOriginal = e.title,
        )
    }

    data class Score(val impact: Int, val direction: String, val category: String)

    /** Ocena wpływu i kierunku na podstawie słów kluczowych w oryginalnym (angielskim) tytule. */
    fun score(title: String): Score {
        val rel = NewsRelevance.classify(title)
        if (rel.keep || !rel.keep) {
            return Score(rel.impact, rel.direction, NewsRelevance.categoryFor(rel))
        }
        val t = title.lowercase(Locale.US)
        val evergreen = EVERGREEN.containsMatchIn(title.trim())
        val geo = GEO_PAT.containsMatchIn(t)
        val policy = POLICY_PAT.containsMatchIn(t)
        val macro = MACRO_KW.containsMatchIn(t)
        val market = MARKET_MOVE.containsMatchIn(t)
        val mega = MEGACAP.containsMatchIn(t)
        var impact = 2
        if (market || mega || macro) impact = 3
        if ((geo || policy) && (market || mega)) impact = 4
        if ((geo || policy) && market && Regex("(futures|nasdaq|s&p|\\bdow\\b|wall street)").containsMatchIn(t) &&
            BEARISH_KW.containsMatchIn(t)
        ) impact = 5
        if (macro && Regex("(surprise|hotter|cooler|unexpected|emergency|shock)").containsMatchIn(t)) impact = 4
        if (evergreen) impact = minOf(impact, 2)
        val bear = BEARISH_KW.findAll(t).count()
        val bull = BULLISH_KW.findAll(t).count()
        val dir = when {
            evergreen -> "NEUTRALNY"
            bear > bull -> "SPADKOWY"
            bull > bear -> "WZROSTOWY"
            else -> "NEUTRALNY"
        }
        val cat = when {
            impact >= 4 -> "WAŻNE"
            macro || policy -> "MAKRO"
            else -> "RYNEK"
        }
        return Score(impact, dir, cat)
    }

    fun parseRss(source: String, xml: String, cutoff: Instant, now: Instant): List<RawEntry> {
        val out = ArrayList<RawEntry>()
        for (m in ITEM_RE.findAll(xml)) {
            val block = m.groupValues[1]
            var title = cleanXml(TAG_TITLE.find(block)?.groupValues?.get(1) ?: "")
            if (source == "FinancialJuice") title = NewsRelevance.stripWirePrefix(title)
            var src = source
            if (source.startsWith("Google News")) {
                val idx = title.lastIndexOf(" - ")
                if (idx > 10 && title.length - idx < 45) {
                    src = source + " / " + title.substring(idx + 3).trim()
                    title = title.substring(0, idx).trim()
                }
            }
            if (title.length < 12 || !RELEVANT.containsMatchIn(title) || NOISE.containsMatchIn(title)) continue
            val link = cleanXml(TAG_LINK.find(block)?.groupValues?.get(1) ?: "")
            val dateStr = cleanXml(TAG_DATE.find(block)?.groupValues?.get(1) ?: "")
            val pub = parseRfcDate(dateStr) ?: continue
            if (!pub.isAfter(cutoff) || pub.isAfter(now.plusSeconds(300))) continue
            out.add(RawEntry(src, title, link, pub))
        }
        return out
    }

    fun dedupe(sorted: List<RawEntry>): List<RawEntry> {
        val urls = HashSet<String>()
        val titles = HashSet<String>()
        val out = ArrayList<RawEntry>()
        for (e in sorted) {
            val u = normalizeUrl(e.url)
            val t = normTitle(e.title)
            if (t.length < 8) continue
            if (u.isNotEmpty() && u in urls) continue
            if (!titles.add(t)) continue
            if (u.isNotEmpty()) urls.add(u)
            out.add(e)
        }
        return out
    }

    fun normTitle(t: String): String =
        t.lowercase(Locale.US)
            .replace(Regex("[^a-z0-9ąćęłńóśźż ]+"), " ")
            .replace(Regex("\\s+"), " ")
            .trim()

    private fun translateToPolish(text: String): String? = try {
        // wojskowe „strike” -> „attack”, żeby tłumacz nie zwracał „strajk”
        val q = URLEncoder.encode(NewsTextTools.prepareForTranslation(text), "UTF-8")
        val url = "https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=pl&dt=t&q=" + q
        val req = Request.Builder().url(url).header("User-Agent", UA).build()
        translateClient.newCall(req).execute().use { resp ->
            if (!resp.isSuccessful) return null
            val body = resp.body?.string() ?: return null
            val root = JSONArray(body)
            val segs = root.optJSONArray(0) ?: return null
            val sb = StringBuilder()
            for (i in 0 until segs.length()) {
                val seg = segs.optJSONArray(i)?.optString(0) ?: continue
                sb.append(seg)
            }
            sb.toString().trim().ifEmpty { null }?.let { NewsTextTools.fixPolishStrike(text, it) }
        }
    } catch (_: Exception) {
        null
    }

    private fun loadTranslationCache(context: Context?): MutableMap<String, String> {
        val out = LinkedHashMap<String, String>()
        val raw = context?.applicationContext?.getSharedPreferences(RadarRepository.PREFS, Context.MODE_PRIVATE)
            ?.getString(KEY_TR_CACHE, null) ?: return out
        try {
            val o = JSONObject(raw)
            val it = o.keys()
            while (it.hasNext()) {
                val k = it.next()
                out[k] = o.optString(k)
            }
        } catch (_: Exception) {
        }
        return out
    }

    private fun saveTranslationCache(context: Context, cache: Map<String, String>, recent: List<String>) {
        try {
            // trzymaj najpierw bieżące tytuły, potem resztę, maks. 300 wpisów
            val o = JSONObject()
            var n = 0
            for (t in recent) {
                val v = cache[t] ?: continue
                o.put(t, v); n++
            }
            for ((k, v) in cache) {
                if (n >= 300) break
                if (!o.has(k)) { o.put(k, v); n++ }
            }
            context.applicationContext.getSharedPreferences(RadarRepository.PREFS, Context.MODE_PRIVATE)
                .edit().putString(KEY_TR_CACHE, o.toString()).apply()
        } catch (_: Exception) {
        }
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
        s = s.replace(Regex("<[^>]+>"), " ")
        s = decodeEntities(s)
        return s.replace(Regex("\\s+"), " ").trim()
    }

    fun decodeEntities(input: String): String {
        var s = input
            .replace("&amp;", "&")
            .replace("&quot;", "\"")
            .replace("&#39;", "'")
            .replace("&apos;", "'")
            .replace("&lt;", "<")
            .replace("&gt;", ">")
            .replace("&nbsp;", " ")
        s = Regex("&#x([0-9a-fA-F]+);").replace(s) { m ->
            m.groupValues[1].toIntOrNull(16)?.let { String(Character.toChars(it)) } ?: m.value
        }
        s = Regex("&#(\\d+);").replace(s) { m ->
            m.groupValues[1].toIntOrNull()?.let { String(Character.toChars(it)) } ?: m.value
        }
        return s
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
                put("published_at_ms", it.publishedAtMs ?: 0L)
                put("title_original", it.titleOriginal ?: "")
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
                    publishedAtMs = n.optLong("published_at_ms", 0L).takeIf { it > 0L },
                    titleOriginal = n.optString("title_original").ifBlank { null },
                )
            )
        }
        out
    } catch (_: Exception) {
        emptyList()
    }
}
