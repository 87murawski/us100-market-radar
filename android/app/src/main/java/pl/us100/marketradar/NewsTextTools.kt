package pl.us100.marketradar

import java.util.Locale

/**
 * Wersja 1.6.1:
 * 1. Poprawka tłumaczenia maszynowego: wojskowe „strike” (np. „US strike on Cuba”) bywa tłumaczone jako „strajk”.
 *    Przed tłumaczeniem zamieniamy wojskowe „strike” na „attack”, a po tłumaczeniu poprawiamy ewentualne „strajk”.
 *    Strajki pracownicze (workers on strike, labor strike, strike over pay) zostają bez zmian.
 * 2. Grupowanie podobnych nagłówków o tym samym wydarzeniu z różnych redakcji (np. kilka nagłówków o ataku na Kubę).
 */
object NewsTextTools {
    private val PLACES = listOf(
        "cuba", "havana", "iran", "tehran", "israel", "gaza", "lebanon", "beirut", "syria", "damascus", "yemen",
        "houthi", "houthis", "iraq", "baghdad", "ukraine", "kyiv", "kiev", "russia", "moscow", "taiwan", "venezuela",
        "caracas", "korea", "afghanistan", "pakistan", "india", "libya", "sudan", "somalia", "qatar", "saudi",
        "targets", "target", "sites", "site", "facilities", "facility", "bases", "base", "positions", "ships",
        "vessels", "refinery", "nuclear", "port", "capital", "rebels", "militants", "forces", "troops", "infrastructure",
    )
    private val PLACE_ALT = PLACES.joinToString("|")
    private val ACTOR_ALT = "u\\.?s\\.?|us|american|israeli|russian|ukrainian|iranian|military|drone|missile|air|precision|retaliatory|deadly|joint"

    private val LABOR = Regex(
        "(\\bworkers?\\b|\\bunions?\\b|\\blabou?r\\b|\\bemployees\\b|walkout|\\bwages?\\b|\\bpay\\b|pickett?|\\bcontract\\b|industrial action|" +
            "\\bon strike\\b|strike action|\\bstriking\\b|\\bstrikes? over\\b|teachers|pilots|nurses|dockworkers|autoworkers|\\buaw\\b|teamsters|" +
            "\\brail\\w*|\\bwriters\\b|\\bactors\\b|\\bstaff\\b|\\bjobs? action\\b|general strike|nationwide strike|strike vote|threaten(s|ed)? to strike|plan(s|ned)? to strike)",
        RegexOption.IGNORE_CASE
    )

    private val MILITARY_WORD = Regex(
        "(\\bmilitary\\b|\\bmissile|\\bdrones?\\b|\\bairstrikes?\\b|air strikes?|\\battack|\\bwar\\b|\\bnavy\\b|pentagon|\\bbombs?\\b|\\btroops\\b|\\barmy\\b|retaliat)",
        RegexOption.IGNORE_CASE
    )

    private val PLACE_STRIKE = Regex("\\b(" + PLACE_ALT + ")\\s+(strikes?|struck)\\b", RegexOption.IGNORE_CASE)
    private val STRIKE_ON_PLACE = Regex("\\b(strikes?|struck)\\s+(on|against)\\s+(the\\s+)?(" + PLACE_ALT + ")\\b", RegexOption.IGNORE_CASE)
    private val ACTOR_STRIKE = Regex("\\b(" + ACTOR_ALT + ")\\s+strikes?\\b", RegexOption.IGNORE_CASE)
    private val STRUCK_PLACE = Regex("\\bstruck\\s+(the\\s+)?(" + PLACE_ALT + ")\\b", RegexOption.IGNORE_CASE)
    private val AIRSTRIKE = Regex("\\bair[ -]?strikes?\\b", RegexOption.IGNORE_CASE)

    /** Czy „strike” w tekście oznacza uderzenie wojskowe (a nie strajk pracowniczy). */
    fun isMilitaryStrike(text: String): Boolean {
        val t = text.lowercase(Locale.US)
        if (!Regex("\\b(strikes?|struck|airstrikes?)\\b").containsMatchIn(t)) return false
        if (AIRSTRIKE.containsMatchIn(t)) return true
        val anchored = PLACE_STRIKE.containsMatchIn(t) || STRIKE_ON_PLACE.containsMatchIn(t) || ACTOR_STRIKE.containsMatchIn(t) ||
            STRUCK_PLACE.containsMatchIn(t)
        // wersja 1.11: kontekst geopolityczny ma pierwszeństwo; słowa o strajku pracowniczym dopasowane tylko jako całe wyrazy
        val hasPlace = Regex("\\b(" + PLACE_ALT.take(PLACE_ALT.indexOf("|targets")) + ")\\b").containsMatchIn(t)
        if (anchored) return true
        if (LABOR.containsMatchIn(t) && !MILITARY_WORD.containsMatchIn(t)) return false
        if (hasPlace) return true
        if (GEO_STRIKE_CONTEXT.containsMatchIn(t)) return true
        return false
    }

    private val GEO_STRIKE_CONTEXT = Regex(
        "(before (the )?strikes|after (the )?strikes|more (us |u\\.s\\. )?strikes|strikes were|further strikes|new strikes|" +
            "congress\\w* .{0,40}strikes|strikes? against|military strike|precision strike)",
        RegexOption.IGNORE_CASE,
    )

    /** Tekst wysyłany do tłumacza: wojskowe strike/strikes/struck -> attack/attacks/attacked. */
    fun prepareForTranslation(text: String): String {
        if (!isMilitaryStrike(text)) return text
        var s = text
        s = Regex("\\bair[ -]?strikes\\b", RegexOption.IGNORE_CASE).replace(s, "air attacks")
        s = Regex("\\bair[ -]?strike\\b", RegexOption.IGNORE_CASE).replace(s, "air attack")
        s = Regex("\\bstrikes\\b", RegexOption.IGNORE_CASE).replace(s) { m -> keepCase(m.value, "attacks") }
        s = Regex("\\bstrike\\b", RegexOption.IGNORE_CASE).replace(s) { m -> keepCase(m.value, "attack") }
        s = Regex("\\bstruck\\b", RegexOption.IGNORE_CASE).replace(s) { m -> keepCase(m.value, "attacked") }
        return s
    }

    private fun keepCase(original: String, replacement: String): String =
        if (original.firstOrNull()?.isUpperCase() == true) replacement.replaceFirstChar { it.uppercase() } else replacement

    private val STRAJK_FORMS = listOf(
        "strajkami" to "atakami", "strajkach" to "atakach", "strajkiem" to "atakiem", "strajków" to "ataków",
        "strajkom" to "atakom", "strajku" to "ataku", "strajki" to "ataki", "strajk" to "atak",
    )

    /** Poprawia polskie tłumaczenie, jeśli wojskowe „strike” zostało przetłumaczone jako „strajk”. */
    private val PL_GEO = Regex(
        "\\b(kub[aiyęą]?|kubań\\w*|iran\\w*|izrael\\w*|gaz[aęyie]|ukrain\\w*|rosj\\w*|rosyj\\w*|tajwan\\w*|" +
            "wenezuel\\w*|jemen\\w*|syri\\w*|liban\\w*|irak\\w*)\\b",
        RegexOption.IGNORE_CASE,
    )
    private val PL_LABOR = Regex(
        "(pracown|związk|zwiazk|wynagrodz|\\bpłac|protest pracown|strajk\\w* (generaln|pracownicz)|związki zawodowe)",
        RegexOption.IGNORE_CASE,
    )

    fun fixPolishStrike(original: String?, polish: String): String {
        if (!polish.contains("strajk", ignoreCase = true)) return polish
        val orig = original ?: ""
        val military = orig.isNotBlank() && isMilitaryStrike(orig)
        val geoPl = PL_GEO.containsMatchIn(polish) && !PL_LABOR.containsMatchIn(polish)
        val geoOrig = orig.isNotBlank() && GEO_STRIKE_CONTEXT.containsMatchIn(orig) && !PL_LABOR.containsMatchIn(polish)
        if (orig.isNotBlank() && LABOR.containsMatchIn(orig) && !military && !geoPl && !geoOrig) return polish
        if (!military && !geoPl && !geoOrig) return polish
        var s = polish
        for ((bad, good) in STRAJK_FORMS) {
            s = Regex("\\b" + bad + "\\b", RegexOption.IGNORE_CASE).replace(s) { m -> keepCase(m.value, good) }
        }
        return s
    }

    private val LEGAL_CHARGE = Regex("\\b(charg(e|es|ed|ing)|criminal charges)\\b", RegexOption.IGNORE_CASE)
    private val FEE_CONTEXT = Regex("\\b(fees?|pricing|subscription|cost|costs|billing|electric|utility)\\b", RegexOption.IGNORE_CASE)

    /** Wersja 1.8: poprawia typowe potknięcia tłumacza (charges -> zarzuty, premarket -> przed sesją, chip crash). */
    fun fixMarketTranslation(original: String?, polish: String): String {
        if (polish.isBlank()) return polish
        val o = original ?: ""
        var s = polish
        if (LEGAL_CHARGE.containsMatchIn(o) && !FEE_CONTEXT.containsMatchIn(o)) {
            s = Regex("\\bpobiera opłatę od\\b", RegexOption.IGNORE_CASE).replace(s, "stawia zarzuty")
            s = Regex("\\bpobieraj[ąa] opłaty od\\b", RegexOption.IGNORE_CASE).replace(s, "stawiają zarzuty")
            s = Regex("\\bopłat(a|y|ę|ami|ach)?\\b", RegexOption.IGNORE_CASE).replace(s, "zarzuty")
        }
        if (Regex("pre-?market|premarket", RegexOption.IGNORE_CASE).containsMatchIn(o)) {
            s = Regex("\\b(na |w )?rynku przedrynkow\\w*", RegexOption.IGNORE_CASE).replace(s, "przed sesją")
            s = Regex("\\bprzedrynkow\\w*", RegexOption.IGNORE_CASE).replace(s, "przed sesją")
            s = Regex("\\bprzed rynkiem\\b", RegexOption.IGNORE_CASE).replace(s, "przed sesją")
            s = Regex("\\bprzedpremierow\\w*", RegexOption.IGNORE_CASE).replace(s, "przed sesją")
            s = Regex("\\bprzed wprowadzeniem na rynek\\b", RegexOption.IGNORE_CASE).replace(s, "przed sesją")
            s = Regex("\\bpre-?market\\b", RegexOption.IGNORE_CASE).replace(s, "przed sesją")
        }
        if (Regex("chips?\\b.{0,12}\\b(crash|sell-?off|rout)|\\b(crash|sell-?off|rout)\\b.{0,20}chips?\\b", RegexOption.IGNORE_CASE).containsMatchIn(o)) {
            s = Regex("\\b(awaria|katastrofa|wypadek|rozbicie) (chipów|półprzewodników|układów)", RegexOption.IGNORE_CASE)
                .replace(s) { m -> "gwałtowny spadek " + m.groupValues[2] }
        }
        s = Regex("\\bDo Jones\\b").replace(s, "Dow Jones")
        s = NewsRelevance.stripWirePrefix(s)
        if (Regex("\\bon cuba\\b", RegexOption.IGNORE_CASE).containsMatchIn(o)) {
            s = Regex("\\bna Kubie\\b").replace(s, "w sprawie Kuby")
            s = Regex("\\bo Kubie\\b").replace(s, "w sprawie Kuby")
        }
        if (Regex("\\bcubans\\b", RegexOption.IGNORE_CASE).containsMatchIn(o)) {
            s = Regex("\\bKUBAŃCY\\b").replace(s, "KUBAŃCZYCY")
            s = Regex("\\bKubańcy\\b").replace(s, "Kubańczycy")
        }
        if (Regex("\\bactual\\b", RegexOption.IGNORE_CASE).containsMatchIn(o)) {
            s = Regex("\\bRzeczywist(e|a|y)\\b", RegexOption.IGNORE_CASE).replace(s, "odczyt")
            s = Regex("\\bAktualn(e|a|y)\\b", RegexOption.IGNORE_CASE).replace(s, "odczyt")
        }
        return s.replace("\u00a0", " ").trim()
    }

    // ------------------------------------------------------------------
    // Grupowanie podobnych nagłówków
    // ------------------------------------------------------------------

    private val STOP = setOf(
        "the", "a", "an", "of", "to", "in", "on", "after", "as", "and", "for", "with", "from", "by", "at", "is", "are", "was",
        "were", "be", "been", "that", "this", "its", "it", "their", "about", "into", "over", "up", "down", "nearly", "almost",
        "today", "says", "said", "say", "stock", "stocks", "future", "futures", "market", "markets", "nasdaq", "dow", "jones",
        "wall", "street", "share", "shares", "investor", "investors", "trader", "traders", "premarket", "pre", "index", "indices",
        "us", "american", "trading", "week", "session", "open", "close", "fall", "falls", "falling", "fell", "drop", "drops",
        "slide", "slides", "sliding", "lower", "higher", "gain", "gains", "rise", "rises", "rising", "extend", "extends", "loss",
        "losses", "weigh", "weighs", "hit", "hits", "sentiment", "jitters", "worries", "worry", "falter", "falters", "deepen",
        "deepens", "unsettle", "unsettles", "amid", "following", "statement", "announces", "announced", "launch", "launches",
        "than", "more", "how", "why", "what", "will", "could", "can", "may", "new", "news", "live", "update", "updates", "report",
        "reports", "exclusive", "dec", "december", "day", "morning", "ahead", "before", "while", "but", "not", "has", "have",
        "had", "his", "her", "who", "which", "when", "off", "out", "all", "top", "big", "here", "you", "your",
    )

    private val SYNONYMS = mapOf(
        "struck" to "strike", "strikes" to "strike", "attack" to "strike", "attacks" to "strike", "attacked" to "strike",
        "airstrike" to "strike", "airstrikes" to "strike", "tension" to "strike", "tensions" to "strike",
        "havana" to "cuba", "cuban" to "cuba", "curbs" to "curb", "restrictions" to "curb", "restriction" to "curb",
        "controls" to "curb", "chips" to "chip", "cubas" to "cuba",
        // wersja 1.12: "biggest enemy" i "most dangerous enemy" to ten sam cytat
        "biggest" to "dangerou", "greatest" to "dangerou",
    )

    /** Kraje/miejsca, które zwykle wskazują konkretne wydarzenie geopolityczne. */
    private val GEO_ANCHORS = setOf(
        "cuba", "iran", "israel", "gaza", "lebanon", "syria", "yemen", "houthi", "iraq", "ukraine", "russia", "taiwan",
        "venezuela", "korea", "afghanistan", "pakistan", "india", "libya", "sudan", "somalia", "qatar", "saudi", "greenland",
        "canada", "mexico", "europe",
    )

    private val MILITARY_FAMILY = setOf("strike", "military", "missile", "drone", "war", "invasion", "bomb", "bombing", "retaliation")

    private val PL_SYNONYMS = mapOf(
        "kubę" to "cuba", "kuby" to "cuba", "kubie" to "cuba", "kuba" to "cuba", "kubą" to "cuba", "hawanie" to "cuba",
        "atak" to "strike", "ataku" to "strike", "ataki" to "strike", "ataków" to "strike", "uderzenie" to "strike",
        "uderzeniu" to "strike", "uderzenia" to "strike", "uderzył" to "strike", "uderzyły" to "strike", "strajk" to "strike",
        "strajku" to "strike", "strajkiem" to "strike", "napięcia" to "strike",
    )

    fun keywords(title: String): Set<String> {
        var t = title.lowercase(Locale.US).replace('’', '\'')
        t = t.replace("u.s.", "us").replace("air strike", "airstrike").replace("air-strike", "airstrike")
        val out = HashSet<String>()
        for (raw in Regex("[a-ząćęłńóśźż]+").findAll(t).map { it.value }) {
            var w = PL_SYNONYMS[raw] ?: raw
            w = SYNONYMS[w] ?: w
            if (w in STOP || w.length < 3) continue
            if (w.length > 4 && w.endsWith("s") && w.all { it.code < 128 } && !w.endsWith("ss")) w = w.dropLast(1)
            w = SYNONYMS[w] ?: w
            if (w in STOP) continue
            out.add(w)
        }
        return out
    }

    private fun geoAnchors(k: Set<String>) = k.filter { it in GEO_ANCHORS }.toSet()

    /** Czy dwa nagłówki opisują to samo wydarzenie (na podstawie słów kluczowych). */
    fun sameEvent(a: String, b: String): Boolean {
        val ka = keywords(a)
        val kb = keywords(b)
        if (ka.isEmpty() || kb.isEmpty()) return false
        if (ka == kb) return true
        val ga = geoAnchors(ka)
        val gb = geoAnchors(kb)
        val inter = ka.intersect(kb)
        // to samo miejsce + to samo działanie wojskowe (np. Kuba + atak), nawet jeśli jeden nagłówek wspomina też inny kraj
        if (ga.intersect(gb).any { it in inter } && inter.any { it in MILITARY_FAMILY }) return true
        // różne miejsca albo miejsce tylko w jednym nagłówku: nie łączymy (np. atak na Kubę vs ograniczenia chipów)
        if (ga != gb) return false
        if (inter.size < 3) return false
        val jaccard = inter.size.toDouble() / ka.union(kb).size
        val overlap = inter.size.toDouble() / minOf(ka.size, kb.size)
        return jaccard >= 0.5 || overlap >= 0.8
    }

    data class Candidate<T>(
        val value: T,
        val title: String,
        val timeMs: Long?,
        val priority: Int,
    )

    const val WINDOW_MS = 18L * 3600_000L

    /**
     * Zostawia po jednym reprezentancie z każdej grupy podobnych nagłówków.
     * Kolejność reprezentantów odpowiada kolejności wejściowej; reprezentant to element o najwyższym priority
     * (np. wiadomość z serwera/Gemini, potem wyższy wpływ).
     */
    fun <T> cluster(items: List<Candidate<T>>, windowMs: Long = WINDOW_MS): List<T> {
        val order = items.indices.sortedWith(compareByDescending<Int> { items[it].priority }.thenBy { it })
        val reps = ArrayList<Int>()
        val repOf = HashMap<Int, Int>()
        for (i in order) {
            val c = items[i]
            val match = reps.firstOrNull { r ->
                val rc = items[r]
                val close = c.timeMs == null || rc.timeMs == null || Math.abs(c.timeMs - rc.timeMs) <= windowMs
                close && sameEvent(c.title, rc.title)
            }
            if (match == null) {
                reps.add(i)
                repOf[i] = i
            } else {
                repOf[i] = match
            }
        }
        val kept = reps.toHashSet()
        return items.indices.filter { it in kept }.map { items[it].value }
    }

    fun isPhoneItem(n: NewsItem): Boolean = n.id.startsWith("live_") || n.source.startsWith("Telefon")

    private fun priorityOf(n: NewsItem): Int {
        var p = n.impact * 10
        if (!isPhoneItem(n)) p += 1000
        val orig = n.titleOriginal
        if (orig != null && n.titlePl.contains("strajk", true) && isMilitaryStrike(orig)) p -= 5
        return p
    }

    /** Scala podobne wiadomości w liście wyświetlanej w aplikacji i poprawia tłumaczenie „strike”. */
    fun dedupeNews(items: List<NewsItem>): List<NewsItem> {
        val fixed = items.map { n ->
            val t = fixMarketTranslation(n.titleOriginal, fixPolishStrike(n.titleOriginal, n.titlePl))
            if (t == n.titlePl) n else n.copy(titlePl = t)
        }
        val clustered = cluster(fixed.map { Candidate(it, it.titleOriginal ?: it.titlePl, it.publishedAtMs, priorityOf(it)) })
        return collapseStoryKeys(clustered)
    }

    /** Wersja 1.12: jedna wiadomość na sprawę (np. cytat Trumpa o "enemy"), także gdy słowa kluczowe się różnią. */
    private val STORY_KEYS = listOf(
        "fedenemy" to Regex("trump.{0,60}\\benemy\\b|\\benemy\\b.{0,60}trump|(fed|federal reserve).{0,40}enemy|enemy.{0,40}(fed|federal reserve)"),
    )

    fun storyKey(title: String): String {
        val t = title.lowercase(Locale.US).replace('’', '\'')
        for ((k, rx) in STORY_KEYS) if (rx.containsMatchIn(t)) return k
        return ""
    }

    private fun collapseStoryKeys(items: List<NewsItem>): List<NewsItem> {
        val best = HashMap<String, Int>()
        items.forEachIndexed { i, n ->
            val k = storyKey(n.titleOriginal ?: n.titlePl)
            if (k.isEmpty()) return@forEachIndexed
            val cur = best[k]
            if (cur == null || priorityOf(n) > priorityOf(items[cur])) best[k] = i
        }
        return items.filterIndexed { i, n ->
            val k = storyKey(n.titleOriginal ?: n.titlePl)
            if (k.isEmpty()) true else {
                val b = best[k] ?: i
                if (b == i) true else {
                    val tb = items[b].publishedAtMs
                    val tn = n.publishedAtMs
                    tb != null && tn != null && Math.abs(tb - tn) > 24L * 3600_000L
                }
            }
        }
    }
}
