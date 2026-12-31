package pl.us100.marketradar

import org.json.JSONObject
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap
import kotlin.math.abs
import kotlin.math.max

/**
 * v1.17: wspólne reguły kierunku i wpływu dla telefonu i backendu.
 * Wzorce: android/app/src/main/resources/news_scoring_rules.json.
 * Odpowiedniki w Pythonie: backend/shared_news_score.py oraz backend/impact_scale.py.
 */
object SharedNewsScore {
    const val UP = "WZROSTOWY"
    const val DOWN = "SPADKOWY"
    const val NEUTRAL = "NEUTRALNY"

    private val bundled: JSONObject by lazy {
        val stream = SharedNewsScore::class.java.classLoader!!.getResourceAsStream("news_scoring_rules.json")
            ?: error("Brak news_scoring_rules.json")
        stream.bufferedReader(Charsets.UTF_8).use { JSONObject(it.readText()) }
    }
    @Volatile private var remote: JSONObject? = null
    private val data: JSONObject get() = remote ?: bundled
    private val patterns: JSONObject get() = data.getJSONObject("patterns")

    fun bundledRulesVersion(): Int = bundled.optInt("rules_version", 1)

    /**
     * v1.19: reguły pobrane z serwera zastępują wbudowane, jeśli są poprawne i nie starsze.
     * Zwraca true, gdy reguły z serwera są używane.
     */
    fun installRules(json: String?): Boolean {
        if (json.isNullOrBlank()) return false
        return try {
            val obj = JSONObject(json)
            val pats = obj.getJSONObject("patterns")
            if (pats.length() < 10) return false
            if (obj.optInt("rules_version", 1) < bundledRulesVersion()) return false
            val keys = pats.keys()
            while (keys.hasNext()) compile(pats.getString(keys.next()))
            remote = obj
            cache.clear()
            true
        } catch (_: Exception) {
            false
        }
    }

    fun usingRemoteRules(): Boolean = remote != null

    private fun directionOverride(title: String): String {
        val rules = data.optJSONArray("direction_overrides") ?: return ""
        val t = title.replace('’', '\'')
        for (i in 0 until rules.length()) {
            val rule = rules.optJSONObject(i) ?: continue
            val start = rule.optString("start", "")
            if (start.isNotEmpty() && !compile(start).containsMatchIn(t)) continue
            if (!allMatch(rule.optJSONArray("require"), t)) continue
            if (anyMatch(rule.optJSONArray("exclude"), t)) continue
            val named = rule.optJSONArray("exclude_patterns")
            var excluded = false
            if (named != null) for (j in 0 until named.length()) {
                val k = named.optString(j)
                if (patterns.has(k) && has(k, t)) excluded = true
            }
            if (excluded) continue
            val d = rule.optString("direction", "")
            if (d == UP || d == DOWN || d == NEUTRAL) return d
        }
        return ""
    }

    private fun allMatch(arr: org.json.JSONArray?, t: String): Boolean {
        if (arr == null) return true
        for (i in 0 until arr.length()) if (!compile(arr.getString(i)).containsMatchIn(t)) return false
        return true
    }

    private fun anyMatch(arr: org.json.JSONArray?, t: String): Boolean {
        if (arr == null) return false
        for (i in 0 until arr.length()) if (compile(arr.getString(i)).containsMatchIn(t)) return true
        return false
    }
    private val cache = ConcurrentHashMap<String, Regex>()

    /** Python traktuje polskie litery jako część słowa; zachowujemy to samo w Kotlinie. */
    private fun compile(p: String): Regex {
        val out = StringBuilder()
        var inClass = false
        var i = 0
        while (i < p.length) {
            val c = p[i]
            if (c == '\\' && i + 1 < p.length) {
                val n = p[i + 1]
                if (n == 'w') out.append(if (inClass) "\\p{L}\\p{N}_" else "[\\p{L}\\p{N}_]")
                else out.append(c).append(n)
                i += 2
                continue
            }
            if (c == '[' && !inClass) inClass = true
            else if (c == ']' && inClass) inClass = false
            out.append(c)
            i++
        }
        return Regex(out.toString(), RegexOption.IGNORE_CASE)
    }

    private fun literal(p: String): Regex = cache.getOrPut("L:" + p) { compile(p) }

    private fun x(p: String, t: String): Boolean = literal(p).containsMatchIn(t)

    private fun r(k: String): Regex = cache.getOrPut("K:" + k) {
        val p = patterns
        val derived = when (k) {
            "market_start" -> {
                val g = p.getString("_GROUP")
                "(?:the )?(" + g + "(?:\\s*(?:,|and|&|oraz|i)\\s*" + g + ")*)\\b"
            }
            "market_up" -> "\\b" + p.getString("_UP") + "\\b"
            "market_down" -> "\\b" + p.getString("_DOWN") + "\\b"
            else -> p.getString(k)
        }
        compile(derived)
    }

    fun has(k: String, t: String): Boolean = r(k).containsMatchIn(t)
    private fun remove(k: String, t: String): String = r(k).replace(t, " ")

    fun normalize(title: String?): String =
        (title ?: "").lowercase(Locale.ROOT).replace('’', '\'').replace('‘', '\'')
            .replace(Regex("^\\s*financialjuice\\s*:\\s*"), "")
            .replace(Regex("\\s+"), " ").trim()

    data class Macro(
        val label: String,
        val diff: Double?,
        val bigSurprise: Boolean,
        val direction: String,
        val impact: Int,
        val secondary: Boolean,
        val extreme: Boolean,
    )

    private fun value(s: String): Pair<Double?, String> {
        val m = r("_NUM_UNIT_RE").find(s) ?: return null to ""
        return m.groupValues[1].replace(',', '.').toDoubleOrNull() to m.groupValues[2].uppercase(Locale.ROOT)
    }

    fun isMinorMacro(title: String): Boolean {
        val t = title.lowercase(Locale.ROOT)
        if (!has("MINOR_MACRO_DATA", t)) return false
        val data = has("DATA_PRINT", t) || has("FED_ROUTINE", t) || x("""\bfed\b|\bcushing\b|w cushingu""", t)
        if (!data) return false
        if (!has("DATA_PRINT", t) && x("""\b(nasdaq|s&p 500|wall street|us stocks)\b""", t)) return false
        return true
    }

    fun parseMacro(title: String): Macro? {
        val raw = NewsRelevance.stripWirePrefix(title)
        if (raw.isEmpty()) return null
        val t = raw.lowercase(Locale.ROOT)
        val ma = r("_ACTUAL_RE").find(raw) ?: return null
        val minor = isMinorMacro(raw)
        val usLike = minor || has("US_MARK", t) ||
            x("chicago pmi|eia crude|philly fed|empire state|ism |jolts|nonfarm|non-farm", t)
        if (!usLike) return null
        if (has("FOREIGN_ECON", t) && !has("US_MARK", t)) return null
        if (!minor && !(has("MAJOR_US_PRINT", t) || has("MACRO", t))) return null

        val actual = ma.groupValues[1].trim()
        val forecast = r("_FORECAST_RE").find(raw)?.groupValues?.get(1)?.trim() ?: ""
        val (a, unit) = value(actual)
        val f = if (forecast.isNotEmpty()) value(forecast).first else null

        val infl = x("""\bcpi\b|\bpce\b|\bppi\b|inflation|unemployment|jobless|initial claims""", t)
        val oil = x("crude oil inventories|eia crude|oil inventories|gasoline inventories", t)
        val pmi = x("""\bpmi\b|\bism\b|confidence|sentiment|philly fed|empire state""", t)
        val jobs = x("""nonfarm|non-farm|\bnfp\b|\badp\b""", t)
        var diff: Double? = null
        var big = false
        var dir = NEUTRAL
        if (a != null && f != null) {
            val d = a - f
            diff = d
            fun set(bigLimit: Double, limit: Double, inverse: Boolean) {
                big = abs(d) >= bigLimit
                if (abs(d) >= limit) dir = if ((d > 0) != inverse) UP else DOWN
            }
            when {
                oil -> set(2.0, 1.5, true)
                pmi -> set(1.5, 0.5, false)
                jobs -> set(35.0, 10.0, false)
                infl -> if (unit == "K") set(15.0, 5.0, true) else set(0.2, 0.05, true)
                unit == "%" -> set(0.2, 0.05, false)
                else -> {
                    val rel = d / max(abs(f), 1.0)
                    big = abs(d) >= 0.5 * max(abs(f), 1.0) && abs(rel) >= 0.15
                    // Big surprise threshold in backend: abs(d) / max(abs(f), 1) >= .15
                    big = abs(rel) >= 0.15 && abs(d) >= 0.5
                    if (abs(rel) >= 0.05) dir = if (d > 0) UP else DOWN
                }
            }
        }
        val crude = has("HEADLINE_CRUDE", t) && !minor
        var extreme = false
        if (crude) {
            val factor = when (unit) { "K" -> 0.001; "B" -> 1000.0; else -> 1.0 }
            val d = diff
            extreme = d != null && abs(d * factor) >= 4.0
            big = false
            dir = NEUTRAL
        }
        if (minor) {
            big = false
            dir = NEUTRAL
        }
        var label = ""
        val names = data.getJSONArray("macro_names")
        for (i in 0 until names.length()) {
            val pair = names.getJSONArray(i)
            if (x(pair.getString(0), t)) {
                label = pair.getString(1)
                break
            }
        }
        if (label.isEmpty()) {
            label = raw.substring(0, ma.range.first).trim(' ', ':', '-', '–').ifEmpty { "Odczyt makro USA" }
        }
        return Macro(label, diff, big, dir, if (minor) 2 else if (big) 4 else 3, crude, extreme)
    }

    private fun marketColour(original: String): String {
        val t = literal("""^(?:snapshot|breaking|update(?: \d+)?|live|stock market today)\s*[:\-–]?\s*""").replace(original, "")
        if (literal("""(?:a |the )?(?:rally|surge|rebound|sell-?off) (?:of|in) (?:ai |tech |us |u\.s\. )?(?:stocks|shares)""").matchAtPrefix(t) ||
            literal("""(?:rally|rajd|wzrost|wzrosty|odbici\w*|spad\w*) (?:akcji|na giełd\w*|nasdaq\w*)""").matchAtPrefix(t)) {
            return if (literal("sell-?off|spad").matchAtPrefix(t)) DOWN else UP
        }
        val t2 = literal("""^(?:early |late |premarket |after-hours |u\.s\.\s+(?=stock futures))""").replace(t, "")
        val m = r("market_start").find(t2)?.takeIf { it.range.first == 0 } ?: return ""
        val rest = t2.substring(m.range.last + 1)
        val clause = literal(""";|\bas\b|\bafter\b|\bahead\b|\bbefore\b|\bamid\b|\bmimo\b|(?<=\w)\.\s""").split(rest, 2)[0]
        val head = clause.split(Regex("\\s+")).filter { it.isNotEmpty() }.take(9).joinToString(" ")
        if (x("""\b(sees|expects?|forecasts?|predicts?|analysts?)\b""", head)) return ""
        val up = r("market_up").find(head)
        val down = r("market_down").find(head)
        if (up == null && down == null) return if (original.startsWith("stock market today")) NEUTRAL else ""
        if (up != null && down != null) {
            if (x("""\bmixed\b|\blittle changed\b""", head)) return NEUTRAL
            return if (up.range.first < down.range.first) UP else DOWN
        }
        if (down != null) {
            return if (literal("mixed|little changed|flat").matches(down.value)) NEUTRAL else DOWN
        }
        return UP
    }

    private fun Regex.matchAtPrefix(t: String): Boolean = find(t)?.range?.first == 0

    fun macroDirection(title: String): String {
        val t = normalize(title)
        val cleaned = remove("purpose", t)
        val foreign = (has("FOREIGN_CB", cleaned) || has("FOREIGN_ECON", cleaned)) && !has("us_context", cleaned)
        if (foreign) return ""
        var neg = false
        var pos = false
        var uncertain = false
        var policy = cleaned
        if (has("hike_negated", policy)) {
            policy = remove("hike_negated", policy)
            uncertain = true
        }
        if (has("cuts_negated", policy)) {
            policy = remove("cuts_negated", policy)
            neg = true
        }
        if (has("hawkish", policy)) neg = true
        if (has("dovish", policy)) pos = true
        if (has("yields_up", cleaned) && !has("yields_reverse", cleaned)) {
            if (!(has("foreign_yield", cleaned) && x("""\b(us|u\.s\.|usa)\b""", cleaned).not())) {
                neg = true
            }
        }
        val hot = has("inflation_hot", cleaned)
        val cool = has("inflation_cool", cleaned)
        if (hot && !cool) neg = true else if (cool && !hot) pos = true
        if (neg && pos) return NEUTRAL
        if (neg) return DOWN
        if (pos) return if (uncertain && !has("dovish", policy)) NEUTRAL else UP
        if (uncertain) return NEUTRAL
        if (x("""\byields?\b""", cleaned) || x("""rentowno\w*""", cleaned)) {
            if (x("""\byields?\b.{0,25}\b(?:lower|fall\w*|fell|drop\w*|declin\w*|eas\w*|slip\w*|dip\w*|retreat\w*)|rentowno\w*.{0,45}(?:spad\w*|niżej)""", cleaned)) return NEUTRAL
        }
        return ""
    }

    private fun count(k: String, t: String): Int =
        r(k).findAll(t).count { m ->
            !has("negation_before", t.substring(max(0, m.range.first - 24), m.range.first))
        }

    private fun political(t: String, direction: String): String {
        if (direction != UP && direction != DOWN) return direction
        if (!has("_POL_ACTOR", t)) return direction
        var cleaned = literal("""\b(trump|putin|kremlin|white house|biden|vance|rubio|xi)\s+(shares|shared)\b""")
            .replace(t) { it.groupValues[1] + " posts" }
        if (x("""\b(charts?|graphs?|photos?|pictures?|videos?|memes?)\b""", cleaned)) {
            cleaned = literal("""(?:'[^']{1,60}'|"[^"]{1,60}"|“[^”]{1,60}”)""").replace(cleaned, " ")
        }
        val market = has("_POL_CLEAR_MARKET", cleaned) || x(
            """\b(?:jumps?|jumped|surged|surges|soars|soared|rises|rose|gains|gained|falls|fell|drops|dropped|plunges|plunged|slides|slid|rallies|rallied)\s+(?:by\s+)?(?:more than\s+|nearly\s+)?[+-]?\d+(?:[.,]\d+)?\s*%""", cleaned)
        if (market) return direction
        if (has("_POL_NEGATED", cleaned) && direction == UP) return NEUTRAL
        if (has("_POL_CONCRETE", cleaned)) return direction
        if (has("_POL_COMMENT", cleaned)) return NEUTRAL
        return direction
    }

    fun direction(title: String): String {
        parseMacro(title)?.let { return it.direction }
        directionOverride(title).takeIf { it.isNotEmpty() }?.let { return it }
        var t = normalize(title)
        if (t.isEmpty() || has("STRUCTURED", t) || has("hypothetical", t)) return NEUTRAL
        t = remove("purpose", t)
        t = remove("negative_rally", t)
        val market = marketColour(t)
        val macro = macroDirection(t)
        val broadStart = x(
            """^(?:(?:snapshot|stock market today)\s*[:,]?\s*)?(?:early |late |premarket |after-hours |the )?(?:(?:us|u\.s\.)\s+)?(?:wall street|nasdaq|s&p|dow|stocks|stock futures|equities|markets|futures|akcje|kontrakty)""", t)
        if (broadStart && (market == UP || market == DOWN)) return market
        if (macro.isNotEmpty()) return macro
        if (market.isNotEmpty()) return political(t, market)

        var down = count("EQUITY_DOWN", t) > 0 || count("pl_down", t) > 0
        var up = count("EQUITY_UP", t) > 0 || count("pl_up", t) > 0
        if (has("pressure", t)) {
            down = true
            up = false
        }
        if (down || up) {
            return political(t, if (down && !up) DOWN else if (up && !down) UP else NEUTRAL)
        }
        if (has("tariff_relief", t)) return political(t, UP)
        if (has("tariff_negative", t)) return political(t, DOWN)
        val good = has("earnings_good", t)
        val bad = has("earnings_bad", t)
        if (good || bad) return if (good && bad) NEUTRAL else if (good) UP else DOWN
        if (has("DEESC", t) && has("MAJOR_ACTOR", t) && !has("DEESC_WEAK", t) && !has("_POL_NEGATED", t)) return political(t, UP)
        if (has("PRESSER", t) && has("MAJOR_ACTOR", t)) return NEUTRAL

        val generic = literal("""\b(?:oil|crude|brent|yields?|dollar|inflation|cpi|pce|rates?)\b(?:\s+\w+){0,2}?\s+(?:rise\w*|rose|rising|higher|surge\w*|jump\w*|gain\w*|climb\w*)""").replace(t, " ")
        val bear = count("BEAR", generic) + count("pl_bear", generic)
        val bull = count("BULL", generic) + count("pl_bull", generic)
        if (bear > 0 && bull == 0) return political(t, DOWN)
        if (bull > 0 && bear == 0) {
            if (x("""\b(?:stocks?|shares|nasdaq|s&p|dow|wall street|equities|nvidia|apple|microsoft|alphabet|amazon|tesla|akcje)\b""", t)) {
                return political(t, UP)
            }
        }
        return NEUTRAL
    }

    /** Podstawowa skala wpływu z backend/impact_scale.py. */
    fun baseImpact(title: String, previousImpact: Int = 3): Int {
        val t = title.lowercase(Locale.ROOT).replace('’', '\'')
        fun h(k: String) = has(k, t)
        if (has("STRUCTURED", title)) return 1
        val ma = parseMacro(title)
        if (ma != null) {
            val label = ma.label.lowercase(Locale.ROOT) + " " + t
            val surprise = ma.diff != null && abs(ma.diff) > 1e-9
            val big = ma.bigSurprise
            if (h("OIL_DETAIL") || isMinorMacro(title)) return 1
            if (h("OIL_HEADLINE") || ma.secondary) return if (previousImpact >= 4 && ma.extreme) 3 else 1
            if (has("CPI_PCE", label)) return if (big) 5 else if (surprise) 4 else 3
            if (has("NFP", label)) return if (big) 4 else 3
            if (has("PPI", label)) return 3
            if (x("""chicago pmi|\bism\b""", label)) return 2
            if (has("CHICAGO_ISM", label)) return 2
            return if (big) 3 else 2
        }
        if (h("OIL_DETAIL") || h("OIL_HEADLINE") || h("OIL_SETTLE") || isMinorMacro(title)) return 1
        val preview = h("PREVIEW")
        if (h("FED_MINUTES")) return if (preview || h("MARKET_COLOUR")) 2 else 3
        if (h("FED_DECISION") && !preview && !x("seeks?|calls?|urges?|wants?|demands?", t)) {
            return if (x("surprise|unexpected|emergency|shock|larger than expected|bigger than expected|50 basis|75 basis|100 basis", t)) 5 else 4
        }
        if (h("CPI_PCE") && !preview) return if (x("hotter|cooler|surprise|unexpected|well above|well below|shock", t)) 5 else 3
        if (h("NFP") && !preview) return if (x("surprise|unexpected|blowout|far (above|below)|much (stronger|weaker)", t)) 4 else 3
        if (h("PPI") && !preview) return 3
        if (h("CHICAGO_ISM") && !preview) return 2
        if (h("TARIFF_SHOCK") && !x("could|may|might|threat", t)) return 5
        if (h("EXPORT_CURBS") && !x("despite|seeks", t)) return 4
        if (h("TARIFF_ANY")) return 3
        if (h("PEACE")) return if (h("PEACE_WEAK") || has("OFFICIAL_COMMENT", title)) 3 else 4
        if (h("WAR_MAJOR") && (h("GEO_PLACE") || t.contains("conducted strikes"))) {
            if (h("MARKET_COLOUR") && !x("hits|strike", t)) return 3
            if (x("raise stakes|motive|misleading|reaction|respond|condemn|ministry|says|said", t)) return 3
            return 5
        }
        if (h("WAR_WORDS") && h("GEO_PLACE")) return 3
        if (h("ELECTION_SHOCK") && (h("AI_NAMES") || h("MEGA")) && x("shock|upset|surprise|wins|victory", t)) return 5
        if (h("EARNINGS")) return if (h("MEGA")) 4 else 3
        if (h("YIELD_SPIKE")) return 4
        if (h("MARKET_COLOUR")) return 2
        if (h("SUDDEN_AI") && (h("AI_NAMES") || h("MEGA"))) return 4
        if (preview) return 2
        if (h("FED_SPEECH") || h("FED_PRESSER")) return 2
        if (h("OPINION")) return 2
        if (has("OFFICIAL_COMMENT", title) && title.contains(":")) return 2
        if (h("AI_NAMES") || h("MEGA")) return 3
        return previousImpact.coerceIn(1, 3)
    }

    fun isAggregator(source: String, url: String): Boolean {
        val s = source.removePrefix("Telefon · ").trim()
        val u = url.lowercase(Locale.ROOT)
        if (s.lowercase(Locale.ROOT).contains("biggo") || u.contains("biggo.com")) return true
        val publisher = if (s.lowercase(Locale.ROOT).startsWith("google news")) {
            if (s.contains("/")) s.substringAfter("/").trim() else ""
        } else s
        if (r("_MAJOR_WIRE").find(publisher)?.range?.first == 0) return false
        return has("_LOW_QUALITY_SOURCE", s) || u.contains("news.google.com/")
    }

    fun impact(title: String, source: String, url: String, late: Boolean, previousImpact: Int = 3): Int {
        var s = baseImpact(title, previousImpact)
        if (late) s -= 1
        if (isAggregator(source, url)) s = minOf(s - 1, 3)
        return s.coerceIn(1, 5)
    }

    fun scorePhone(n: NewsItem): NewsItem {
        val title = n.titleOriginal?.takeIf { it.isNotBlank() } ?: n.titlePl
        val dir = direction(title)
        val cleanTitle = title.lowercase(Locale.ROOT)
        val base = baseImpact(title, 3)
        var impact = base
        if (n.arrivedLate == true) impact -= 1
        if (isAggregator(n.source, n.url)) impact = minOf(impact - 1, 3)
        impact = impact.coerceIn(1, 5)
        return n.copy(
            impact = impact,
            direction = dir,
            sentimentPl = sentimentLabel(null, dir),
            category = if (impact >= 4) "WAŻNE" else if (n.category == "WAŻNE") {
                if (has("fed", cleanTitle)) "MAKRO" else "RYNEK"
            } else n.category,
            summaryPl = "Pobrane bezpośrednio na telefon · ocena wg reguł US100.",
        )
    }
}
