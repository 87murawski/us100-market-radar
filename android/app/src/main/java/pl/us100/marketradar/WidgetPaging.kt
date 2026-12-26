package pl.us100.marketradar

import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min

/**
 * Logika podziału na strony dla widżetu (bez przewijanych list Glance LazyColumn,
 * które na części launcherów, m.in. Xiaomi HyperOS, potrafią być puste).
 * Czysty Kotlin, bez zależności od Androida, żeby dało się to łatwo przetestować.
 */
data class PageSlice(val page: Int, val pageCount: Int, val from: Int, val to: Int) {
    val hasPrev: Boolean get() = page > 0
    val hasNext: Boolean get() = page < pageCount - 1
}

fun pageSlice(total: Int, perPage: Int, requestedPage: Int): PageSlice {
    val size = perPage.coerceAtLeast(1)
    val pages = if (total <= 0) 1 else (total + size - 1) / size
    val page = requestedPage.coerceIn(0, pages - 1)
    val from = min(total, page * size)
    val to = min(total, from + size)
    return PageSlice(page, pages, from, to)
}

/** Nowa strona po kliknięciu strzałki; parametry pochodzą z aktualnie wyświetlonej strony. */
fun nextPage(currentPage: Int, pageCount: Int, delta: Int): Int =
    (currentPage + delta).coerceIn(0, (pageCount - 1).coerceAtLeast(0))

data class WidgetPlan(
    val compact: Boolean,
    val tiny: Boolean,
    val narrow: Boolean,
    val showAnalysis: Boolean,
    val showFooter: Boolean,
    val newsPerPage: Int,
    val analysisLines: Int,
    val analysisCharsPerChunk: Int,
    val analysisPanelDp: Float,
    /** true, gdy analiza nie mieści się pod wiadomościami: wtedy przycisk "ANALIZA AI" przełącza dolną część widżetu. */
    val analysisToggle: Boolean = false,
)

const val NEWS_ROW_DP = 54f
const val PAGER_ROW_DP = 26f
const val ANALYSIS_LINE_DP = 16.5f

/**
 * Szacuje, ile wiadomości i ile linii analizy zmieści się na widżecie o danym rozmiarze.
 * Szacunki są celowo ostrożne (raczej mniej treści niż przycięta).
 * Sekcja wiadomości zajmuje resztę miejsca (defaultWeight), panel analizy ma stałą wysokość.
 */
fun planWidget(widthDp: Float, heightDp: Float, analysisText: String): WidgetPlan {
    val compact = heightDp < 230f
    val tiny = heightDp < 190f
    val narrow = widthDp < 260f
    val showFooter = heightDp >= 170f
    val wantsAnalysis = !tiny && analysisText.isNotBlank()

    val pad = if (compact) 8f else 12f
    val header = if (compact) 34f else 48f
    val spacer = if (compact) 6f else 8f
    val cards = if (compact) 72f else 96f
    val footer = if (showFooter) 26f else 0f
    val remaining = heightDp - 2 * pad - header - spacer - cards - footer
    val newsTop = if (compact) 4f else 8f

    val analysisOverhead = 6f + 12f + PAGER_ROW_DP + 3f // odstęp, padding panelu, nagłówek, odstęp tekstu
    val innerWidth = widthDp - 2 * pad - 20f
    val charsPerLine = max(12f, innerWidth / 6.3f)

    var showAnalysis = false
    var analysisLines = 0
    var panel = 0f
    var toggle = false
    if (wantsAnalysis) {
        val neededLines = kotlin.math.ceil(analysisText.trim().length / charsPerLine).toInt().coerceAtLeast(1)
        // Zostaw miejsce na nagłówek wiadomości i co najmniej jedną wiadomość.
        val minNews = newsTop + PAGER_ROW_DP + NEWS_ROW_DP
        val budget = min(remaining * 0.48f, remaining - minNews)
        val fitLines = floor((budget - analysisOverhead) / ANALYSIS_LINE_DP).toInt()
        // Panel analizy był widoczny od wysokości 190 dp, więc zostaje widoczny także wtedy,
        // gdy miejsca jest mało (wtedy pokazuje jedną linię na część).
        showAnalysis = true
        analysisLines = min(neededLines, max(1, fitLines)).coerceIn(1, 14)
        panel = analysisOverhead + analysisLines * ANALYSIS_LINE_DP + 2f
        // Wiadomości mają pierwszeństwo: zostaw miejsce na ich nagłówek i co najmniej jedną wiadomość.
        val maxPanel = remaining - (newsTop + PAGER_ROW_DP + NEWS_ROW_DP)
        if (panel > maxPanel) {
            if (maxPanel >= analysisOverhead + ANALYSIS_LINE_DP) {
                panel = maxPanel
                analysisLines = max(1, floor((panel - analysisOverhead - 2f) / ANALYSIS_LINE_DP).toInt())
            } else {
                // Za mało miejsca na obie sekcje: pokazujemy wiadomości, analiza dostępna w aplikacji.
                showAnalysis = false
                analysisLines = 0
                panel = 0f
                toggle = heightDp >= 170f
            }
        }
    }

    val newsSection = remaining - (if (showAnalysis) panel else 0f)
    val newsArea = newsSection - newsTop - PAGER_ROW_DP
    val newsPerPage = floor(newsArea / NEWS_ROW_DP).toInt().coerceIn(1, 8)

    val chars = (charsPerLine * max(1, analysisLines) * 0.9f).toInt().coerceAtLeast(16)
    return WidgetPlan(compact, tiny, narrow, showAnalysis, showFooter, newsPerPage, analysisLines, chars, panel, toggle)
}

/** Dzieli tekst analizy na części mieszczące się w [maxChars], tnąc na spacjach. */
fun splitAnalysis(text: String, maxChars: Int): List<String> {
    val t = text.trim().replace(Regex("\\s+"), " ")
    if (t.isEmpty()) return listOf("")
    val limit = maxChars.coerceAtLeast(12)
    if (t.length <= limit) return listOf(t)
    val out = ArrayList<String>()
    var rest = t
    while (rest.length > limit) {
        var cut = rest.lastIndexOf(' ', limit)
        if (cut < limit / 2) cut = limit
        out.add(rest.substring(0, cut).trim())
        rest = rest.substring(cut).trim()
    }
    if (rest.isNotEmpty()) out.add(rest)
    return out
}

/**
 * Plan dla trybu "tylko analiza": dolna część widżetu (tam, gdzie zwykle są wiadomości) pokazuje analizę AI.
 * Używane na niższych widżetach, gdzie analiza nie mieści się pod wiadomościami.
 */
fun planAnalysisOnly(widthDp: Float, heightDp: Float): WidgetPlan {
    val base = planWidget(widthDp, heightDp, "")
    val pad = if (base.compact) 8f else 12f
    val header = if (base.compact) 34f else 48f
    val spacer = if (base.compact) 6f else 8f
    val cards = if (base.compact) 72f else 96f
    val footer = if (base.showFooter) 26f else 0f
    val remaining = heightDp - 2 * pad - header - spacer - cards - footer
    val overhead = 6f + 12f + PAGER_ROW_DP + 3f
    val lines = floor((remaining - overhead) / ANALYSIS_LINE_DP).toInt().coerceIn(1, 30)
    val innerWidth = widthDp - 2 * pad - 20f
    val charsPerLine = max(12f, innerWidth / 6.3f)
    val chars = (charsPerLine * lines * 0.9f).toInt().coerceAtLeast(16)
    return base.copy(analysisLines = lines, analysisCharsPerChunk = chars, analysisPanelDp = remaining)
}
