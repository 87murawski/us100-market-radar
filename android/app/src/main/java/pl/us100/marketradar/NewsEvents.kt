package pl.us100.marketradar

import org.json.JSONObject
import java.time.Instant
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap
import kotlin.math.abs

/** v1.18: wiadomości telefonu oceniane względem US100, zgodnie z backend/news_events.py. */
object NewsEvents {
    private val data: JSONObject by lazy {
        val s = NewsEvents::class.java.classLoader!!.getResourceAsStream("news_event_rules.json")
            ?: error("Brak news_event_rules.json")
        s.bufferedReader(Charsets.UTF_8).use { JSONObject(it.readText()) }
    }
    private val cache = ConcurrentHashMap<String, Regex>()

    private fun compile(p: String): Regex = cache.getOrPut(p) {
        Regex(p.replace("\\w", "[\\p{L}\\p{N}_]"), RegexOption.IGNORE_CASE)
    }
    private fun x(p: String, t: String) = compile(p).containsMatchIn(t)
    private fun h(k: String, t: String) = compile(data.getJSONObject("patterns").getString(k)).containsMatchIn(t)
    private fun matches(group: String, t: String): List<String> {
        val o = data.getJSONObject(group)
        val out = ArrayList<String>()
        val it = o.keys()
        while (it.hasNext()) {
            val k = it.next()
            if (compile(o.getString(k)).containsMatchIn(t)) out.add(k)
        }
        return out.sorted()
    }

    fun title(n: NewsItem): String =
        (n.titleOriginal?.takeIf { it.isNotBlank() } ?: n.titlePl)
            .replace('’', '\'').replace(Regex("^\\s*financialjuice\\s*:\\s*", RegexOption.IGNORE_CASE), "").trim()

    fun normalize(t: String): String =
        t.lowercase(Locale.ROOT).replace('’', '\'')
            .replace(Regex("^\\s*financialjuice\\s*:\\s*"), "")
            .replace(Regex("\\s+"), " ").trim()

    private fun special(n: NewsItem) = n.id.startsWith("cal_rem_") ||
        Regex("^Za \\d+ min \\(\\d{2}:\\d{2}\\):").containsMatchIn(n.titlePl)

    fun noise(n: NewsItem): Boolean {
        if (special(n)) return false
        val t = title(n)
        if (h("NOISE", t) && !h("BROAD", t)) return true
        if (h("ADVICE_SOURCE", n.source)) {
            val actual = x(
                """\b(?:fed|fomc|federal reserve)\b.{0,50}\b(?:cuts|raises|hikes|holds)\b|\b(?:beats|misses|cuts guidance|raises guidance)\b|\b(?:announces|imposes|launches|acquires|acquisition|bankrupt\w*)\b""", t)
            if (!actual) return true
        }
        if (h("TARIFF", t)) {
            val chinaCanada = x("""\b(china|chinese|beijing)\b""", t) && x("""\bcanad\w*""", t) &&
                (h("FOOD", t) || x("""\b(?:select|certain|some)\b.{0,30}\b(?:canadian|imports|goods)\b""", t))
            if (chinaCanada && !h("US", t) && !h("BROAD_CONTEXT", t)) return true
            if (x("""\bhaiti\w*\b""", t) && !h("BROAD_CONTEXT", t)) return true
        }
        return false
    }

    private fun kind(t: String): String {
        if (!h("TARIFF", t)) return ""
        if (h("REQUEST", t)) return "request"
        if (h("END_RELIEF", t) || h("RELIEF_NEG", t)) return "impose"
        if (h("RELIEF", t)) return "relief"
        if (x("""\bretaliat\w*""", t)) return "retaliate"
        return "impose"
    }

    fun eventKey(n: NewsItem): String {
        if (special(n)) return ""
        val t = title(n)
        if (!h("TARIFF", t) || h("BROAD", t) || SharedNewsScore.parseMacro(t) != null) return ""
        val ps = matches("products", t)
        val k = kind(t)
        val countries = matches("countries", t)
        val stage = if (h("SPECULATIVE", t)) "proposal" else "actual"
        var actor = ""
        val m = compile("""^\s*(?:breaking:\s*)?(china|chinese|canada|canadian|mexico|eu|european union|india|brazil|japan)\b""").find(t)
        if (m != null && x("""\b(?:impos\w*|slaps?|retaliat\w*|suspend\w*|waiv\w*|adjusts?|announc\w*)\b""", t)) {
            val first = m.groupValues[1].lowercase(Locale.ROOT)
            val us = h("US", t)
            if (!x("""\b(?:stocks?|shares|companies|miners)\b""", t) || !us) {
                if (x("""\bchina(?:'s)?\b.{0,35}\b(?:imposes|slaps|retaliat\w*)\b""", t) || !us) {
                    actor = mapOf("chinese" to "china", "canadian" to "canada", "european union" to "eu")[first] ?: first
                }
            }
        }
        if (ps.isNotEmpty()) {
            var target = ""
            if (countries.size == 1 && actor.isEmpty()) {
                if (x("""\btariffs?\s+(?:\w+\s+){0,5}(?:on|from)\s+(?:\w+\s+){0,4}(?:china|chinese|canada|canadian|mexico|mexican|brazil\w*|india\w*|europe\w*|eu)\b|\b(?:brazilian|canadian|mexican|indian)\s+(?:airplanes?|steel|alumini?um|copper|cars?)\b""", t)) {
                    target = countries.joinToString(",")
                }
            }
            return "tariff|$actor|${ps.joinToString(",")}|$target|$k|$stage"
        }
        if (countries.isEmpty()) return ""
        return "tariff|$actor|general|${countries.joinToString(",")}|$k|$stage"
    }

    fun correct(n: NewsItem): NewsItem {
        if (!NewsTextTools.isPhoneItem(n) || special(n)) return n
        val t = title(n)
        if (SharedNewsScore.parseMacro(t) != null) return n
        var out = n
        fun set(d: String, summary: String) {
            val changed = out.direction != d
            out = out.copy(
                direction = d,
                sentimentPl = sentimentLabel(null, d),
                summaryPl = if (changed || d == "NEUTRALNY") summary else out.summaryPl,
            )
        }
        val ps = matches("products", t)
        val k = kind(t)
        val broad = h("BROAD", t)
        if (k.isNotEmpty()) {
            var d = ""
            var summary = ""
            when (k) {
                "request" -> {
                    d = "NEUTRALNY"
                    summary = "Apel o zmianę ceł nie jest decyzją; kierunek dla US100 pozostaje niepewny."
                }
                "relief" -> {
                    d = "WZROSTOWY"
                    summary = "Ograniczenie lub zawieszenie ceł zmniejsza presję na koszty i wspiera nastroje na rynku akcji."
                }
                "impose", "retaliate" -> {
                    if (x("""\b(?:impos\w*|slap\w*|slapped|sets?|announc\w*|tariff order|tariff decision)\b""", t) || ps.isNotEmpty()) {
                        d = "SPADKOWY"
                        summary = if (ps.isNotEmpty() && setOf("copper", "aluminium", "steel", "lumber").containsAll(ps))
                            "Nowe cła na surowce podnoszą koszty produkcji, co jest niekorzystne dla US100. Wzrost cen surowca lub lokalnych spółek nie oznacza korzyści dla indeksu."
                        else "Nowe lub wyższe cła zwiększają koszty i niepewność, co jest niekorzystne dla US100."
                    }
                }
            }
            if (d.isNotEmpty() && !broad && !h("SPECULATIVE", t)) set(d, summary)
            val cap = when {
                k == "request" -> 2
                ps.isNotEmpty() && setOf("copper", "aluminium", "steel", "lumber", "aircraft", "solar", "furniture").containsAll(ps) -> 3
                h("SPECULATIVE", t) -> 3
                else -> 5
            }
            if (out.impact > cap) out = out.copy(impact = cap, category = if (out.category == "WAŻNE") "MAKRO" else out.category)
        }
        if (!broad && x("""\b(cybersecurity|cyber|defence|defense|oil|energy|insurance)\s+stocks?\s+(?:climb\w*|ris\w*|rose|rall\w*|surg\w*|jump\w*|gain\w*)\b""", t) &&
            x("""\b(theft|hack\w*|breach|attack\w*|war|risks?)\b""", t)) {
            val bad = x("""\b(google|alphabet|microsoft|nvidia|amazon|apple|meta|openai|anthropic)\b""", t)
            set(if (bad) "SPADKOWY" else "NEUTRALNY",
                if (bad) "Informacja o ryzyku w dużej spółce technologicznej jest niekorzystna dla US100, mimo wzrostu wąskiego sektora."
                else "Wzrost wąskiego sektora reagującego na ryzyko nie wskazuje korzyści dla całego US100.")
        }
        if (!broad && x("""\b(?:jumped|rose|gained|surged|rallied)\b.{0,100}\bthen\b.{0,30}\b(?:fell|dropped|declined|lost)\b""", t)) {
            set("NEUTRALNY", "Podsumowanie wcześniejszych, przeciwnych ruchów jednej spółki; nie wskazuje obecnego kierunku US100.")
        }
        return out
    }

    private fun close(a: NewsItem, b: NewsItem): Boolean {
        val x = a.publishedAtMs ?: return true
        val y = b.publishedAtMs ?: return true
        return abs(x - y) <= 24L * 3600_000L
    }

    /**
     * Świeży serwer czyta te same kanały co telefon. Wtedy telefon dodaje tylko depesze
     * opublikowane po rozpoczęciu ostatniej aktualizacji serwera.
     */
    fun phoneCandidates(
        direct: List<NewsItem>,
        serverUpdatedAt: String,
        now: Instant,
        suppressed: List<String> = emptyList(),
    ): List<NewsItem> {
        val fresh = RadarData.serverFresh(serverUpdatedAt, now)
        val serverTime = MarketSchedule.parseIsoInstant(serverUpdatedAt)?.toEpochMilli()
        val blocked = suppressed.map { normalize(it) }.toSet()
        return direct.filter { n ->
            if (!NewsTextTools.isPhoneItem(n) || special(n)) true
            else if (noise(n) || normalize(title(n)) in blocked) false
            else if (fresh && serverTime != null) (n.publishedAtMs ?: 0L) > serverTime
            else true
        }
    }

    fun cleanup(items: List<NewsItem>): List<NewsItem> {
        val filtered = items.filterNot { NewsTextTools.isPhoneItem(it) && noise(it) }.map { correct(it) }
        // Serwer ma pierwszeństwo; następnie wcześniejsza depesza telefonu.
        val priority = filtered.indices.sortedWith(
            compareBy<Int> { if (NewsTextTools.isPhoneItem(filtered[it])) 1 else 0 }
                .thenBy { filtered[it].publishedAtMs ?: Long.MAX_VALUE }
        )
        val kept = ArrayList<Pair<String, NewsItem>>()
        val removed = HashSet<Int>()
        for (i in priority) {
            val n = filtered[i]
            val key = eventKey(n)
            if (key.isEmpty()) continue
            if (kept.any { it.first == key && close(it.second, n) }) removed.add(i)
            else kept.add(key to n)
        }
        return filtered.filterIndexed { i, _ -> i !in removed }
    }
}
