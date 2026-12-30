package pl.us100.marketradar

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.widget.Toast
import androidx.compose.runtime.Composable
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.longPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.ColorFilter
import androidx.glance.GlanceId
import androidx.glance.Image
import androidx.glance.ImageProvider
import androidx.glance.GlanceModifier
import androidx.glance.GlanceTheme
import androidx.glance.LocalSize
import androidx.glance.action.ActionParameters
import androidx.glance.action.actionParametersOf
import androidx.glance.action.actionStartActivity
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetManager
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.SizeMode
import androidx.glance.appwidget.action.ActionCallback
import androidx.glance.appwidget.action.actionRunCallback
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.provideContent
import androidx.glance.appwidget.state.updateAppWidgetState
import androidx.glance.appwidget.updateAll
import androidx.glance.background
import androidx.glance.currentState
import androidx.glance.layout.Alignment
import androidx.glance.layout.Box
import androidx.glance.layout.Column
import androidx.glance.layout.Row
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.fillMaxWidth
import androidx.glance.layout.height
import androidx.glance.layout.padding
import androidx.glance.layout.size
import androidx.glance.layout.width
import androidx.glance.state.PreferencesGlanceStateDefinition
import androidx.glance.text.FontWeight
import androidx.glance.text.Text
import androidx.glance.text.TextAlign
import androidx.glance.text.TextStyle
import androidx.glance.unit.ColorProvider
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext

private val Bg = Color(0xFF0A0D12)
private val Card = Color(0xFF141922)
private val TextMain = Color(0xFFF3F4F6)
private val TextMuted = Color(0xFF9CA3AF)
private val TextSoft = Color(0xFFC3C8D1)
private val Green = Color(0xFF22C55E)
private val Red = Color(0xFFEF4444)
private val Amber = Color(0xFFF59E0B)
private val Orange = Color(0xFFF97316)
private val Blue = Color(0xFF3B82F6)

private fun cp(c: Color) = ColorProvider(c)

private fun trendColor(status: String): Color = when (status) {
    "WZROSTOWY" -> Green
    "SPADKOWY" -> Red
    else -> Amber
}

private fun sentimentColorW(label: String): Color = when (label) {
    "KORZYSTNA" -> Green
    "NIEKORZYSTNA" -> Red
    else -> TextMuted
}

private fun categoryColor(cat: String): Color = when (cat) {
    "WAŻNE", "NAGŁY RUCH" -> Red
    "MAKRO" -> Blue
    else -> Orange
}

private val KEY_REVISION = intPreferencesKey("revision")
private val KEY_STATUS = stringPreferencesKey("status_text")
private val KEY_STATUS_AT = longPreferencesKey("status_at")
private const val STATUS_VISIBLE_MS = 6000L

private val NEWS_ID = ActionParameters.Key<String>("news_id")

/**
 * Odświeża wszystkie widżety. Zwiększa licznik w stanie Glance, który jest czytany
 * WEWNĄTRZ provideContent - dzięki temu aktywna sesja Glance na pewno przerysuje widżet
 * z nowymi danymi (wcześniej dane były czytane poza provideContent i mogły zostać stare).
 */
object RadarWidgetUpdater {
    suspend fun updateAll(context: Context, status: String? = null) {
        try {
            val widget = RadarWidget()
            val ids = GlanceAppWidgetManager(context).getGlanceIds(RadarWidget::class.java)
            for (id in ids) {
                updateAppWidgetState(context, PreferencesGlanceStateDefinition, id) { prefs ->
                    prefs.toMutablePreferences().apply {
                        this[KEY_REVISION] = (this[KEY_REVISION] ?: 0) + 1
                        if (status != null) {
                            this[KEY_STATUS] = status
                            this[KEY_STATUS_AT] = System.currentTimeMillis()
                        }
                    }
                }
                widget.update(context, id)
            }
        } catch (_: Exception) {
            // widżet może nie być dodany
        }
    }

    suspend fun clearStatus(context: Context) {
        try {
            val widget = RadarWidget()
            val ids = GlanceAppWidgetManager(context).getGlanceIds(RadarWidget::class.java)
            for (id in ids) {
                updateAppWidgetState(context, PreferencesGlanceStateDefinition, id) { prefs ->
                    prefs.toMutablePreferences().apply {
                        this[KEY_REVISION] = (this[KEY_REVISION] ?: 0) + 1
                        remove(KEY_STATUS)
                    }
                }
                widget.update(context, id)
            }
        } catch (_: Exception) {
        }
    }

    fun toast(context: Context, text: String) {
        Handler(Looper.getMainLooper()).post {
            try {
                Toast.makeText(context.applicationContext, text, Toast.LENGTH_SHORT).show()
            } catch (_: Exception) {
            }
        }
    }
}

class RadarWidgetReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget: GlanceAppWidget = RadarWidget()

    override fun onEnabled(context: Context) {
        super.onEnabled(context)
        RadarRefreshWorker.schedulePeriodic(context)
        RadarRefreshWorker.refreshNow(context)
    }
}

/** Przycisk odświeżania na widżecie. */
class RefreshAction : ActionCallback {
    override suspend fun onAction(context: Context, glanceId: GlanceId, parameters: ActionParameters) {
        RadarWidgetUpdater.updateAll(context, "Odświeżam…")
        val before = RadarRepository.cached(context)?.updatedLabel
        val result = withContext(Dispatchers.IO) { RadarRepository.refresh(context) }
        val err = RadarRepository.lastError(context)
        val msg = when {
            result.isFailure -> "Błąd odświeżania"
            err != null -> "Brak połączenia – pokazuję ostatnie dane"
            else -> "Odświeżono" + (result.getOrNull()?.updatedTimePl?.let { " · cena " + it } ?: "")
        }
        RadarWidgetUpdater.updateAll(context, msg)
        RadarWidgetUpdater.toast(context, msg)
        // po chwili chowamy komunikat w stopce
        delay(STATUS_VISIBLE_MS)
        RadarWidgetUpdater.clearStatus(context)
        @Suppress("UNUSED_VARIABLE") val unused = before
    }
}

/** Przycisk X przy wiadomości: ukrywa przeczytaną wiadomość. */
class DismissNewsAction : ActionCallback {
    override suspend fun onAction(context: Context, glanceId: GlanceId, parameters: ActionParameters) {
        val id = parameters[NEWS_ID] ?: return
        DismissedNews.dismiss(context, id)
        RadarWidgetUpdater.updateAll(context)
    }
}


private val KEY_NEWS_PAGE = intPreferencesKey("news_page")
private val KEY_ANALYSIS_PAGE = intPreferencesKey("analysis_page")
private val PAGE_CURRENT = ActionParameters.Key<Int>("page_current")
private val PAGE_COUNT = ActionParameters.Key<Int>("page_count")
private val PAGE_DELTA = ActionParameters.Key<Int>("page_delta")

/** Strzałki ◀ ▶ przy wiadomościach: pokazują poprzednią / następną porcję wiadomości. */
class NewsPageAction : ActionCallback {
    override suspend fun onAction(context: Context, glanceId: GlanceId, parameters: ActionParameters) {
        val target = nextPage(parameters[PAGE_CURRENT] ?: 0, parameters[PAGE_COUNT] ?: 1, parameters[PAGE_DELTA] ?: 0)
        updateAppWidgetState(context, PreferencesGlanceStateDefinition, glanceId) { prefs ->
            prefs.toMutablePreferences().apply {
                this[KEY_NEWS_PAGE] = target
                this[KEY_REVISION] = (this[KEY_REVISION] ?: 0) + 1
            }
        }
        RadarWidget().update(context, glanceId)
    }
}

/** Strzałki ◀ ▶ przy analizie AI: pokazują poprzednią / następną część analizy. */
class AnalysisPageAction : ActionCallback {
    override suspend fun onAction(context: Context, glanceId: GlanceId, parameters: ActionParameters) {
        val target = nextPage(parameters[PAGE_CURRENT] ?: 0, parameters[PAGE_COUNT] ?: 1, parameters[PAGE_DELTA] ?: 0)
        updateAppWidgetState(context, PreferencesGlanceStateDefinition, glanceId) { prefs ->
            prefs.toMutablePreferences().apply {
                this[KEY_ANALYSIS_PAGE] = target
                this[KEY_REVISION] = (this[KEY_REVISION] ?: 0) + 1
            }
        }
        RadarWidget().update(context, glanceId)
    }
}

private val KEY_ANALYSIS_VIEW = booleanPreferencesKey("analysis_view")

/** Przycisk "ANALIZA AI" / "WIADOMOŚCI" na niższych widżetach: przełącza dolną część widżetu. */
class ToggleAnalysisViewAction : ActionCallback {
    override suspend fun onAction(context: Context, glanceId: GlanceId, parameters: ActionParameters) {
        updateAppWidgetState(context, PreferencesGlanceStateDefinition, glanceId) { prefs ->
            prefs.toMutablePreferences().apply {
                this[KEY_ANALYSIS_VIEW] = !(this[KEY_ANALYSIS_VIEW] ?: false)
                this[KEY_REVISION] = (this[KEY_REVISION] ?: 0) + 1
            }
        }
        RadarWidget().update(context, glanceId)
    }
}

class RadarWidget : GlanceAppWidget() {

    // Exact: układ dopasowuje się do faktycznego rozmiaru widżetu (różne ekrany, także Mix Flip).
    override val sizeMode: SizeMode = SizeMode.Exact

    override val stateDefinition = PreferencesGlanceStateDefinition

    override suspend fun provideGlance(context: Context, id: GlanceId) {
        provideContent {
            // Stan i dane czytane wewnątrz kompozycji, żeby każda zmiana stanu przerysowała widżet.
            val prefs = currentState<Preferences>()
            val revision = prefs[KEY_REVISION] ?: 0
            val statusAt = prefs[KEY_STATUS_AT] ?: 0L
            val status = prefs[KEY_STATUS]?.takeIf {
                System.currentTimeMillis() - statusAt < STATUS_VISIBLE_MS + 2000L
            }
            val data = RadarRepository.cached(context)
            val dismissed = DismissedNews.ids(context)
            val newsPage = prefs[KEY_NEWS_PAGE] ?: 0
            val analysisPage = prefs[KEY_ANALYSIS_PAGE] ?: 0
            val analysisView = prefs[KEY_ANALYSIS_VIEW] ?: false
            val configured = RadarRepository.isConfigured(context)
            GlanceTheme {
                WidgetContent(data, configured, dismissed, status, revision, newsPage, analysisPage, analysisView)
            }
        }
    }
}

@Composable
private fun WidgetContent(
    data: RadarData?,
    configured: Boolean,
    dismissed: Set<String>,
    status: String?,
    revision: Int,
    newsPage: Int,
    analysisPage: Int,
    analysisView: Boolean,
) {
    val size: DpSize = LocalSize.current
    val w = size.width
    val h = size.height

    val news = data?.news?.filter { it.id !in dismissed } ?: emptyList()
    val plan = planWidget(w.value, h.value, data?.analysisPl ?: "")
    val compact = plan.compact
    val narrow = plan.narrow

    // Glance (RemoteViews) pokazuje maksymalnie 10 bezpośrednich dzieci w jednej kolumnie.
    // Główna kolumna ma najwyżej 6 dzieci.
    Column(
        modifier = GlanceModifier
            .fillMaxSize()
            .background(cp(Bg))
            .cornerRadius(22.dp)
            .padding(if (compact) 8.dp else 12.dp)
    ) {
        Header(data, narrow, compact)
        Spacer(GlanceModifier.height(if (compact) 6.dp else 8.dp))

        if (data == null) {
            Box(
                modifier = GlanceModifier.fillMaxWidth().defaultWeight().background(cp(Card)).cornerRadius(14.dp).padding(12.dp)
                    .clickable(actionStartActivity<MainActivity>()),
                contentAlignment = Alignment.Center
            ) {
                Text(
                    text = if (configured) "Brak danych. Dotknij ⟳, aby odświeżyć." else "Otwórz aplikację i w Ustawieniach wpisz adres radar.json.",
                    style = TextStyle(color = cp(TextSoft), fontSize = 13.sp),
                    maxLines = 3
                )
            }
        } else {
            Cards(data, w, compact)

            // Na niższym widżecie analiza nie mieści się pod wiadomościami: przycisk przełącza dolną część.
            val toggleMode = plan.analysisToggle && data.analysisPl.isNotBlank()
            val analysisOnly = toggleMode && analysisView

            if (analysisOnly) {
                val ap = planAnalysisOnly(w.value, h.value)
                val chunks = splitAnalysis(data.analysisPl, ap.analysisCharsPerChunk)
                val slice = pageSlice(chunks.size, 1, analysisPage)
                Column(
                    modifier = GlanceModifier.fillMaxWidth().defaultWeight()
                        .padding(top = 6.dp)
                        .background(cp(Card)).cornerRadius(14.dp)
                        .padding(horizontal = 10.dp, vertical = 6.dp)
                ) {
                    AnalysisPagerHeader(slice, showBackToNews = true, stale = data.newsStale)
                    Text(
                        text = chunks[slice.from.coerceAtMost(chunks.size - 1)],
                        style = TextStyle(color = cp(TextMain), fontSize = 12.sp),
                        maxLines = ap.analysisLines,
                        modifier = GlanceModifier.fillMaxWidth().padding(top = 3.dp)
                            .clickable(actionStartActivity<MainActivity>())
                    )
                }
            } else {
                // Sekcja wiadomości - zwykłe widoki, porcjami po kilka wiadomości, strzałki ◀ ▶ zmieniają stronę.
                Column(modifier = GlanceModifier.fillMaxWidth().defaultWeight().padding(top = if (compact) 4.dp else 8.dp)) {
                    val slice = pageSlice(news.size, plan.newsPerPage, newsPage)
                    NewsPagerHeader(news.size, slice, compact, data.news.isNotEmpty(), showAnalysisButton = toggleMode)
                    if (news.isEmpty()) {
                        Text(
                            text = if (data.news.isEmpty()) "Brak nowych ważnych wydarzeń dla US100." else "Wszystkie wiadomości przeczytane. Przywrócisz je w aplikacji.",
                            style = TextStyle(color = cp(TextMuted), fontSize = 12.sp),
                            modifier = GlanceModifier.padding(vertical = 6.dp).clickable(actionStartActivity<MainActivity>())
                        )
                    } else {
                        for (i in slice.from until slice.to) {
                            NewsRow(news[i])
                        }
                    }
                }
            }

            if (plan.showAnalysis) {
                val chunks = splitAnalysis(data.analysisPl, plan.analysisCharsPerChunk)
                val slice = pageSlice(chunks.size, 1, analysisPage)
                Column(
                    modifier = GlanceModifier.fillMaxWidth().height(plan.analysisPanelDp.dp)
                        .padding(top = 6.dp)
                        .background(cp(Card)).cornerRadius(14.dp)
                        .padding(horizontal = 10.dp, vertical = 6.dp)
                ) {
                    AnalysisPagerHeader(slice, showBackToNews = false, stale = data.newsStale)
                    Text(
                        text = chunks[slice.from.coerceAtMost(chunks.size - 1)],
                        style = TextStyle(color = cp(TextMain), fontSize = 12.sp),
                        maxLines = plan.analysisLines,
                        modifier = GlanceModifier.fillMaxWidth().padding(top = 3.dp)
                            .clickable(actionStartActivity<MainActivity>())
                    )
                }
            }

            if (plan.showFooter) {
                Footer(data, compact, status)
            }
        }
    }
}

@Composable
private fun PagerArrow(label: String, enabled: Boolean, action: androidx.glance.action.Action) {
    Box(
        modifier = GlanceModifier
            .size(width = 38.dp, height = 24.dp)
            .background(cp(Card))
            .cornerRadius(13.dp)
            .then(if (enabled) GlanceModifier.clickable(action) else GlanceModifier),
        contentAlignment = Alignment.Center
    ) {
        Text(
            text = label,
            style = TextStyle(
                color = cp(if (enabled) TextMain else Color(0xFF4B5563)),
                fontSize = 14.sp,
                fontWeight = FontWeight.Bold,
                textAlign = TextAlign.Center
            ),
            maxLines = 1
        )
    }
}

/** Nagłówek wiadomości: tytuł z liczbą, zakres np. "1–3 / 20" i strzałki. Najwyżej 4 dzieci. */
@Composable
private fun NewsPagerHeader(count: Int, slice: PageSlice, compact: Boolean, showPager: Boolean, showAnalysisButton: Boolean) {
    Row(
        modifier = GlanceModifier.fillMaxWidth().height(PAGER_ROW_DP.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Text(
            text = if (showAnalysisButton) "NEWSY (" + count + ")" else "INFORMACJE (" + count + ")",
            style = TextStyle(color = cp(TextMain), fontSize = if (compact) 11.sp else 12.sp, fontWeight = FontWeight.Bold),
            maxLines = 1,
            modifier = GlanceModifier.defaultWeight()
        )
        if (showAnalysisButton) {
            Text(
                text = "ANALIZA AI ›",
                style = TextStyle(color = cp(TextMain), fontSize = 11.sp, fontWeight = FontWeight.Bold),
                maxLines = 1,
                modifier = GlanceModifier.background(cp(Card)).cornerRadius(12.dp)
                    .clickable(actionRunCallback<ToggleAnalysisViewAction>())
                    .padding(horizontal = 8.dp, vertical = 4.dp)
            )
            Spacer(GlanceModifier.width(6.dp))
        }
        if (showPager && count > 0 && slice.pageCount > 1) {
            Text(
                text = (slice.from + 1).toString() + "–" + slice.to + " / " + count,
                style = TextStyle(color = cp(TextMuted), fontSize = 11.sp),
                maxLines = 1
            )
            Spacer(GlanceModifier.width(6.dp))
            PagerArrow(
                "◀", slice.hasPrev,
                actionRunCallback<NewsPageAction>(actionParametersOf(PAGE_CURRENT to slice.page, PAGE_COUNT to slice.pageCount, PAGE_DELTA to -1))
            )
            Spacer(GlanceModifier.width(4.dp))
            PagerArrow(
                "▶", slice.hasNext,
                actionRunCallback<NewsPageAction>(actionParametersOf(PAGE_CURRENT to slice.page, PAGE_COUNT to slice.pageCount, PAGE_DELTA to 1))
            )
        }
    }
}

/** Nagłówek analizy AI: tytuł, numer części i strzałki. Najwyżej 5 dzieci. */
@Composable
private fun AnalysisPagerHeader(slice: PageSlice, showBackToNews: Boolean, stale: Boolean) {
    Row(
        modifier = GlanceModifier.fillMaxWidth().height(PAGER_ROW_DP.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Text(
            text = if (stale) "ANALIZA AI · STARA" else "ANALIZA AI",
            style = TextStyle(color = cp(if (stale) Amber else TextSoft), fontSize = 11.sp, fontWeight = FontWeight.Bold),
            maxLines = 1,
            modifier = GlanceModifier.defaultWeight()
        )
        if (showBackToNews) {
            Text(
                text = "‹ WIADOMOŚCI",
                style = TextStyle(color = cp(TextMain), fontSize = 11.sp, fontWeight = FontWeight.Bold),
                maxLines = 1,
                modifier = GlanceModifier.background(cp(Bg)).cornerRadius(12.dp)
                    .clickable(actionRunCallback<ToggleAnalysisViewAction>())
                    .padding(horizontal = 8.dp, vertical = 4.dp)
            )
            Spacer(GlanceModifier.width(6.dp))
        }
        if (slice.pageCount > 1) {
            Text(
                text = "część " + (slice.page + 1) + "/" + slice.pageCount,
                style = TextStyle(color = cp(TextMuted), fontSize = 11.sp),
                maxLines = 1
            )
            Spacer(GlanceModifier.width(6.dp))
            PagerArrow(
                "◀", slice.hasPrev,
                actionRunCallback<AnalysisPageAction>(actionParametersOf(PAGE_CURRENT to slice.page, PAGE_COUNT to slice.pageCount, PAGE_DELTA to -1))
            )
            Spacer(GlanceModifier.width(4.dp))
            PagerArrow(
                "▶", slice.hasNext,
                actionRunCallback<AnalysisPageAction>(actionParametersOf(PAGE_CURRENT to slice.page, PAGE_COUNT to slice.pageCount, PAGE_DELTA to 1))
            )
        }
    }
}

@Composable
private fun Header(data: RadarData?, narrow: Boolean, compact: Boolean) {
    Row(modifier = GlanceModifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Column(modifier = GlanceModifier.defaultWeight().clickable(actionStartActivity<MainActivity>())) {
            Text(
                text = "US100 MARKET RADAR",
                style = TextStyle(color = cp(TextMain), fontSize = if (narrow) 14.sp else 17.sp, fontWeight = FontWeight.Bold),
                maxLines = 1
            )
            if (!compact) {
                Text(
                    text = "AI MARKET INTELLIGENCE",
                    style = TextStyle(color = cp(TextMuted), fontSize = 10.sp),
                    maxLines = 1
                )
            }
        }
        val open = data?.marketOpen == true
        val stale = data?.priceStale == true
        val badgeBg = when {
            open && stale -> Color(0xFF332611)
            open -> Color(0xFF12301F)
            else -> Color(0xFF232A36)
        }
        val badgeFg = when {
            open && stale -> Amber
            open -> Green
            else -> TextMuted
        }
        Box(
            modifier = GlanceModifier
                .background(cp(badgeBg))
                .cornerRadius(12.dp)
                .padding(horizontal = 8.dp, vertical = 4.dp)
        ) {
            Text(
                text = data?.status ?: "—",
                style = TextStyle(
                    color = cp(badgeFg),
                    fontSize = 11.sp,
                    fontWeight = FontWeight.Bold
                ),
                maxLines = 1
            )
        }
        Spacer(GlanceModifier.width(6.dp))
        Box(
            modifier = GlanceModifier
                .size(32.dp)
                .background(cp(Card))
                .cornerRadius(16.dp)
                .clickable(actionRunCallback<RefreshAction>()),
            contentAlignment = Alignment.Center
        ) {
            Text(
                text = "⟳",
                style = TextStyle(color = cp(TextMain), fontSize = 18.sp, textAlign = TextAlign.Center),
                maxLines = 1
            )
        }
    }
}

@Composable
private fun Cards(data: RadarData, w: Dp, compact: Boolean) {
    val cardWidth = (w.value - 24f - 8f) / 2f
    val trendSize: TextUnit = when {
        cardWidth >= 170f -> 20.sp
        cardWidth >= 140f -> 17.sp
        cardWidth >= 115f -> 14.sp
        else -> 12.sp
    }
    val priceSize: TextUnit = when {
        cardWidth >= 150f -> 26.sp
        cardWidth >= 120f -> 22.sp
        else -> 18.sp
    }
    val changeColor = if (data.changePct > 0) Green else if (data.changePct < 0) Red else TextMuted
    val pad = if (compact) 6.dp else 10.dp

    Row(modifier = GlanceModifier.fillMaxWidth().clickable(actionStartActivity<MainActivity>())) {
        Column(
            modifier = GlanceModifier.defaultWeight().background(cp(Card)).cornerRadius(14.dp).padding(pad)
        ) {
            Text(
                text = if (cardWidth >= 150f) data.priceLabel else when {
                    data.priceLabel.contains("zamknięcie") -> "^NDX · " + data.priceLabel.substringAfter("· ").substringBefore(" · nie XTB")
                    data.priceLabel.contains("NDX") -> "US100 (^NDX)"
                    data.priceLabel.contains("opóźn") -> "US100 (NQ=F · opóźn.)"
                    else -> "US100 (NQ=F)"
                },
                style = TextStyle(color = cp(TextMuted), fontSize = 11.sp, fontWeight = FontWeight.Medium),
                maxLines = 1
            )
            Spacer(GlanceModifier.height(if (compact) 2.dp else 4.dp))
            Text(
                text = data.pricePl,
                style = TextStyle(color = cp(TextMain), fontSize = priceSize, fontWeight = FontWeight.Bold),
                maxLines = 1
            )
            Text(
                text = data.changePl,
                style = TextStyle(color = cp(changeColor), fontSize = 12.sp, fontWeight = FontWeight.Medium),
                maxLines = 2
            )
            if (data.liveQqqLabel.isNotBlank()) {
                // wersja 1.12: żywa zmiana QQQ, gdy pokazana cena jest opóźniona albo jest zamknięciem sesji
                val liveColor = if (data.liveQqqChangePct > 0) Green else if (data.liveQqqChangePct < 0) Red else TextMuted
                val liveText = if (cardWidth >= 150f) data.liveQqqLabel.removeSuffix(" · nie XTB")
                    else data.liveQqqLabel.removeSuffix(" · nie XTB").replace("QQQ na żywo: ", "QQQ: ")
                Text(
                    text = liveText,
                    style = TextStyle(color = cp(liveColor), fontSize = if (cardWidth >= 120f) 11.sp else 10.sp, fontWeight = FontWeight.Bold),
                    maxLines = 2
                )
                if (!compact && cardWidth >= 150f && data.liveQqq15mLabel.isNotBlank()) {
                    Text(
                        text = data.liveQqq15mLabel,
                        style = TextStyle(color = cp(TextSoft), fontSize = 10.sp),
                        maxLines = 1
                    )
                }
            }
        }
        Spacer(GlanceModifier.width(8.dp))
        Column(
            modifier = GlanceModifier.defaultWeight().background(cp(Card)).cornerRadius(14.dp).padding(pad)
        ) {
            Text(
                text = "TENDENCJA",
                style = TextStyle(color = cp(TextMuted), fontSize = 11.sp, fontWeight = FontWeight.Medium),
                maxLines = 1
            )
            Spacer(GlanceModifier.height(if (compact) 2.dp else 4.dp))
            Text(
                text = data.trendStatus,
                style = TextStyle(color = cp(trendColor(data.trendStatus)), fontSize = trendSize, fontWeight = FontWeight.Bold),
                maxLines = 1
            )
            if (CurrentMove.isValid(data.moveNowStatus)) {
                Spacer(GlanceModifier.height(if (compact) 2.dp else 4.dp))
                MoveNowBadge(data.moveNowStatus, cardWidth)
            }
            Text(
                text = if (compact || cardWidth < 140f) data.trendBasis else data.trendBasis + (if (data.trendDetail.isNotBlank()) " · " + data.trendDetail else ""),
                style = TextStyle(color = cp(TextMuted), fontSize = 10.sp),
                maxLines = 1
            )
        }
    }
}

/** Strzałka bieżącego ruchu z podpisem "teraz" (wektor, nie emoji). Najwyżej 3 dzieci. */
@Composable
private fun MoveNowBadge(move: String, cardWidth: Float) {
    val color = when (move) {
        CurrentMove.UP -> Green
        CurrentMove.DOWN -> Red
        else -> Orange
    }
    val icon = when (move) {
        CurrentMove.UP -> R.drawable.ic_move_up
        CurrentMove.DOWN -> R.drawable.ic_move_down
        else -> R.drawable.ic_move_flat
    }
    val pill = when (move) {
        CurrentMove.UP -> R.drawable.move_pill_up
        CurrentMove.DOWN -> R.drawable.move_pill_down
        else -> R.drawable.move_pill_flat
    }
    val desc = when (move) {
        CurrentMove.UP -> "Teraz: ruch w górę"
        CurrentMove.DOWN -> "Teraz: ruch w dół"
        else -> "Teraz: konsolidacja"
    }
    val iconSize = if (cardWidth < 115f) 13.dp else 16.dp
    Row(
        modifier = GlanceModifier.background(ImageProvider(pill)).cornerRadius(12.dp)
            .padding(horizontal = if (cardWidth < 115f) 5.dp else 7.dp, vertical = 2.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Image(
            provider = ImageProvider(icon),
            contentDescription = desc,
            modifier = GlanceModifier.size(iconSize),
            colorFilter = ColorFilter.tint(cp(color))
        )
        if (cardWidth >= 100f) {
            Spacer(GlanceModifier.width(4.dp))
            Text(
                text = CurrentMove.LABEL,
                style = TextStyle(color = cp(color), fontSize = if (cardWidth < 115f) 10.sp else 11.sp, fontWeight = FontWeight.Bold),
                maxLines = 1
            )
        }
    }
}

@Composable
private fun NewsRow(item: NewsItem) {
    val color = categoryColor(item.category)
    Row(
        modifier = GlanceModifier.fillMaxWidth().padding(vertical = 2.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Row(
            modifier = GlanceModifier.defaultWeight().clickable(actionStartActivity<MainActivity>()),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Box(
                modifier = GlanceModifier
                    .width(58.dp)
                    .background(cp(color.copy(alpha = 0.18f)))
                    .cornerRadius(7.dp)
                    .padding(vertical = 3.dp),
                contentAlignment = Alignment.Center
            ) {
                Text(
                    text = item.category,
                    style = TextStyle(color = cp(color), fontSize = 10.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center),
                    maxLines = 1
                )
            }
            Spacer(GlanceModifier.width(8.dp))
            Column(modifier = GlanceModifier.defaultWeight()) {
                Text(
                    text = item.titlePl,
                    style = TextStyle(color = cp(TextMain), fontSize = 13.sp, fontWeight = FontWeight.Bold),
                    maxLines = 2
                )
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        text = item.timePl + "  ·  Wpływ: " + item.impact + "/5  ·  ",
                        style = TextStyle(color = cp(TextMuted), fontSize = 10.sp),
                        maxLines = 1
                    )
                    Text(
                        text = sentimentText(item.sentimentPl),
                        style = TextStyle(color = cp(sentimentColorW(item.sentimentPl)), fontSize = 10.sp, fontWeight = FontWeight.Bold),
                        maxLines = 1
                    )
                }
            }
        }
        Spacer(GlanceModifier.width(4.dp))
        Box(
            modifier = GlanceModifier
                .size(30.dp)
                .background(cp(Card))
                .cornerRadius(15.dp)
                .clickable(actionRunCallback<DismissNewsAction>(actionParametersOf(NEWS_ID to item.id))),
            contentAlignment = Alignment.Center
        ) {
            Text(
                text = "✕",
                style = TextStyle(color = cp(TextSoft), fontSize = 14.sp, textAlign = TextAlign.Center),
                maxLines = 1
            )
        }
    }
}

@Composable
private fun Footer(data: RadarData, compact: Boolean, status: String?) {
    Row(
        modifier = GlanceModifier.fillMaxWidth().padding(top = 4.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Text(
            text = status ?: if (data.updatedLabel.isNotBlank()) data.updatedLabel else "Aktualizacja: " + data.updatedTimePl + " (czas PL)",
            style = TextStyle(color = cp(if (status != null) Green else if (data.priceStale) Amber else TextMuted), fontSize = 11.sp, fontWeight = if (status != null) FontWeight.Bold else FontWeight.Normal),
            maxLines = 1,
            modifier = GlanceModifier.defaultWeight()
        )
        if (!compact) {
            Text(
                text = "⟳ Odśwież",
                style = TextStyle(color = cp(TextSoft), fontSize = 11.sp),
                maxLines = 1,
                modifier = GlanceModifier.clickable(actionRunCallback<RefreshAction>()).padding(4.dp)
            )
        }
    }
}
