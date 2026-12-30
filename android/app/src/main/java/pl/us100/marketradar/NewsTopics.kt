package pl.us100.marketradar

import kotlin.math.abs

/** v1.17: ten sam temat w ciągu kilku godzin jest jedną wiadomością; zostaje pierwsze źródło. */
object NewsTopics {
    const val WINDOW_MS = 6L * 3600_000L

    private fun rx(s: String) = Regex(s, RegexOption.IGNORE_CASE)
    private fun text(n: NewsItem): String =
        SharedNewsScore.normalize((n.titleOriginal ?: "") + " | " + n.titlePl)

    private val PREVIEW = rx("""\b(ahead of|await\w*|before (the )?(fed|fomc|cpi|jobs)|loom\w*|upcoming|preview|set to be released|wall street looks for clues|eyes on|w oczekiwaniu|przed publikacją|przed protok\w*)\b""")
    private val FED = rx("""\b(fed(?!\w)|fomc|federal reserve|fedu|fed-u|fedem|rezerw\w* federaln\w*|powell|warsh)\b""")
    private val HIKE = rx("""\bhik\w*|\bhawk\w*|podwyż\w*.{0,20}st\w*|podwyżs\w*.{0,20}st\w*|podnos\w*.{0,20}st\w*|jastrz\w*""")
    private val CUT = rx("""\brate cuts?\b|\bcut\w* (interest )?rates\b|\bdovish\b|obniż\w*.{0,20}st\w*|gołęb\w*""")
    private val POLICY = rx("""\b(interest rates?|monetary policy|tightening)\b|stóp procentowych|polityk\w* pieniężn\w*""")
    private val NEW_DECISION = rx("""\b(emergency|fomc statement)\b|^(fed|federal reserve) (cuts|raises|hikes|lowers) (interest )?rates""")

    private data class Topic(val keys: Set<String>)

    private val COMPANIES = listOf(
        "nvidia" to rx("""\b(nvidia|nvda)\b"""),
        "apple" to rx("""\b(apple|aapl)\b"""),
        "microsoft" to rx("""\b(microsoft|msft)\b"""),
        "alphabet" to rx("""\b(alphabet|google|googl)\b"""),
        "amazon" to rx("""\b(amazon|amzn)\b"""),
        "meta" to rx("""\bmeta\b"""),
        "tesla" to rx("""\b(tesla|tsla)\b"""),
        "anthropic" to rx("""\banthropic\b"""),
    )

    private val EARNINGS = rx("""\b(earnings|quarterly results|quarterly revenue|revenue|guidance)\b|wynik\w* kwartaln\w*|przychod\w*""")
    private val EXPORT = rx("""export (curbs?|controls?|restrictions?|bans?)|chip (curbs?|export|ban)|kontrol\w* eksportu|ograniczeni\w* eksport\w*""")

    fun topics(n: NewsItem): Set<String> {
        val out = HashSet<String>()
        for (title in listOfNotNull(n.titleOriginal, n.titlePl).distinct()) {
            val t = SharedNewsScore.normalize(title)
            val fed = FED.containsMatchIn(t)
            if (fed && SharedNewsScore.has("fed_minutes", t)) out.add("fed-minutes")
            if (fed && !NEW_DECISION.containsMatchIn(t)) {
                if (HIKE.containsMatchIn(t)) out.add("fed-hike")
                else if (CUT.containsMatchIn(t)) out.add("fed-cut")
                else if (POLICY.containsMatchIn(t) && (SharedNewsScore.has("inflation_hot", t))) out.add("fed-policy")
            }
            val us = SharedNewsScore.has("us_context", t) || !(SharedNewsScore.has("FOREIGN_CB", t) || SharedNewsScore.has("FOREIGN_ECON", t))
            if (us && !SharedNewsScore.has("FOREIGN_ECON", t).let { it && !SharedNewsScore.has("us_context", t) }) {
                if (RX_CPI.containsMatchIn(t)) out.add("us-cpi")
                if (RX_PCE.containsMatchIn(t)) out.add("us-pce")
                if (RX_PPI.containsMatchIn(t)) out.add("us-ppi")
                if (RX_NFP.containsMatchIn(t)) out.add("us-nfp")
                if (RX_CLAIMS.containsMatchIn(t)) out.add("us-claims")
            }
            for ((name, pattern) in COMPANIES.take(7)) {
                if (pattern.containsMatchIn(t) && EARNINGS.containsMatchIn(t)) out.add("earnings-" + name)
            }
            if (EXPORT.containsMatchIn(t)) out.add("export-controls")
            val story = NewsRelevance.storyKey(title)
            if (story.isNotEmpty()) out.add("story-" + story)
        }
        return out
    }

    private val RX_CPI = rx("""\bcpi\b|consumer price index|wskaźnik\w* cen konsumpcyjnych""")
    private val RX_PCE = rx("""\bpce\b""")
    private val RX_PPI = rx("""\bppi\b|producer price index""")
    private val RX_NFP = rx("""nonfarm|non-farm|\bnfp\b|payrolls""")
    private val RX_CLAIMS = rx("""jobless claims|wniosk\w* o zasiłek""")

    private fun special(n: NewsItem) = n.id.startsWith("cal_rem_") ||
        Regex("""^Za \d+ min \(\d{2}:\d{2}\):""").containsMatchIn(n.titlePl)

    private fun isPreview(n: NewsItem): Boolean {
        val t = SharedNewsScore.normalize(n.titleOriginal?.takeIf { it.isNotBlank() } ?: n.titlePl)
        return PREVIEW.containsMatchIn(t)
    }

    fun sameTopic(a: NewsItem, b: NewsItem): Boolean {
        if (special(a) || special(b)) {
            return a.id == b.id
        }
        val ua = DirectNewsClient.normalizeUrl(a.url)
        val ub = DirectNewsClient.normalizeUrl(b.url)
        if (ua.isNotEmpty() && ua == ub) return true
        if (a.publishedAtMs != null && b.publishedAtMs != null && abs(a.publishedAtMs - b.publishedAtMs) > WINDOW_MS) return false

        val at = listOfNotNull(a.titleOriginal, a.titlePl).filter { it.isNotBlank() }
        val bt = listOfNotNull(b.titleOriginal, b.titlePl).filter { it.isNotBlank() }
        for (x in at) for (y in bt) {
            if (DirectNewsClient.normTitle(x) == DirectNewsClient.normTitle(y)) return true
        }

        val ka = topics(a)
        val kb = topics(b)
        val fedHike = "fed-hike"
        val fedCut = "fed-cut"
        val oppositeFed = (fedHike in ka && fedCut in kb && fedCut !in ka) ||
            (fedCut in ka && fedHike in kb && fedHike !in ka)

        var topicMatch = (ka intersect kb).isNotEmpty()
        if (!oppositeFed) {
            val fedSignals = setOf("fed-hike", "fed-cut", "fed-policy")
            if ("fed-minutes" in ka && kb.any { it in fedSignals }) {
                if (!(fedHike in ka && fedCut in kb) && !(fedCut in ka && fedHike in kb)) topicMatch = true
            }
            if ("fed-minutes" in kb && ka.any { it in fedSignals }) {
                if (!(fedHike in kb && fedCut in ka) && !(fedCut in kb && fedHike in ka)) topicMatch = true
            }
        } else if (!("fed-minutes" in ka && "fed-minutes" in kb)) {
            topicMatch = (ka intersect kb).any { !it.startsWith("fed-") }
        }

        if (topicMatch) {
            val ap = isPreview(a)
            val bp = isPreview(b)
            if (ap != bp) {
                val preview = if (ap) a else b
                val actual = if (ap) b else a
                // Zapowiedź nie może zastąpić późniejszej publikacji samego wydarzenia.
                if ((preview.publishedAtMs ?: 0L) <= (actual.publishedAtMs ?: 0L)) return false
            }
            return true
        }
        if (oppositeFed) return false
        for (x in at) for (y in bt) if (NewsTextTools.sameEvent(x, y)) return true
        return false
    }

    private fun earlier(a: NewsItem, b: NewsItem): NewsItem {
        val ta = a.publishedAtMs ?: Long.MAX_VALUE
        val tb = b.publishedAtMs ?: Long.MAX_VALUE
        if (ta != tb) return if (ta < tb) a else b
        val pa = NewsTextTools.isPhoneItem(a)
        val pb = NewsTextTools.isPhoneItem(b)
        if (pa != pb) return if (pa) b else a
        return a
    }

    fun uniquePhone(items: List<NewsItem>): List<NewsItem> {
        val groups = ArrayList<NewsItem>()
        for (n in items.sortedBy { it.publishedAtMs ?: Long.MAX_VALUE }) {
            val idx = groups.indexOfFirst { sameTopic(it, n) }
            if (idx < 0) groups.add(n)
            else groups[idx] = earlier(groups[idx], n)
        }
        val ids = groups.toSet()
        return items.filter { it in ids }.distinct().sortedByDescending { it.publishedAtMs ?: 0L }
    }

    fun merge(server: List<NewsItem>, phone: List<NewsItem>, allServer: List<NewsItem> = server): List<NewsItem> {
        val result = ArrayList(server)
        for (p in uniquePhone(phone)) {
            val idx = result.indexOfFirst { sameTopic(it, p) }
            if (idx >= 0) {
                val current = result[idx]
                val first = earlier(current, p)
                if (first !== current && first == p) {
                    // Gdy pierwsze źródło jest z telefonu, zachowujemy je i uzupełniamy zweryfikowanym opisem serwera.
                    result[idx] = if (!NewsTextTools.isPhoneItem(current)) {
                        p.copy(
                            summaryPl = current.summaryPl.ifBlank { p.summaryPl },
                            direction = current.direction,
                            sentimentPl = current.sentimentPl,
                            impact = minOf(p.impact, current.impact),
                        )
                    } else p
                }
            } else if (allServer.none { sameTopic(it, p) }) {
                result.add(p)
            }
        }
        return result.sortedByDescending { it.publishedAtMs ?: 0L }
    }
}
