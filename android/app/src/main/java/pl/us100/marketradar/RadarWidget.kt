package pl.us100.marketradar

import android.content.Context
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.GlanceTheme
import androidx.glance.LocalSize
import androidx.glance.action.ActionParameters
import androidx.glance.action.actionStartActivity
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.SizeMode
import androidx.glance.appwidget.action.ActionCallback
import androidx.glance.appwidget.action.actionRunCallback
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.provideContent
import androidx.glance.background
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
import androidx.glance.text.FontWeight
import androidx.glance.text.Text
import androidx.glance.text.TextAlign
import androidx.glance.text.TextStyle
import androidx.glance.unit.ColorProvider
import kotlinx.coroutines.Dispatchers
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

private fun categoryColor(cat: String): Color = when (cat) {
    "WAŻNE" -> Red
    "MAKRO" -> Blue
    else -> Orange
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
        withContext(Dispatchers.IO) { RadarRepository.refresh(context) }
        RadarWidget().update(context, glanceId)
    }
}

class RadarWidget : GlanceAppWidget() {

    // Exact: układ dopasowuje się do faktycznego rozmiaru widżetu (różne ekrany, także Mix Flip).
    override val sizeMode: SizeMode = SizeMode.Exact

    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val data = RadarRepository.cached(context)
        val configured = RadarRepository.isConfigured(context)
        provideContent {
            GlanceTheme {
                WidgetContent(data, configured)
            }
        }
    }
}

@Composable
private fun WidgetContent(data: RadarData?, configured: Boolean) {
    val size: DpSize = LocalSize.current
    val w = size.width
    val h = size.height

    // Ile miejsca mamy: mały widżet (np. ekran zewnętrzny) pokazuje mniej elementów.
    val compact = h < 230.dp
    val newsCount = when {
        h < 200.dp -> 0
        h < 280.dp -> 1
        h < 340.dp -> 2
        else -> 3
    }
    // ANALIZA AI i stopka są widoczne na każdym średnim i wysokim widżecie.
    val showAnalysis = h >= 280.dp && data != null && data.analysisPl.isNotBlank()
    val showFooter = h >= 200.dp
    val narrow = w < 260.dp

    // UWAGA: Glance (RemoteViews) pokazuje maksymalnie 10 bezpośrednich dzieci w jednej kolumnie.
    // Dlatego wszystkie newsy są w jednej zagnieżdżonej kolumnie, a liczba dzieci głównej kolumny to najwyżej 6.
    Column(
        modifier = GlanceModifier
            .fillMaxSize()
            .background(cp(Bg))
            .cornerRadius(22.dp)
            .padding(if (compact) 8.dp else 12.dp)
            .clickable(actionStartActivity<MainActivity>())
    ) {
        Header(data, narrow, compact)
        Spacer(GlanceModifier.height(if (compact) 6.dp else 10.dp))

        if (data == null) {
            Box(
                modifier = GlanceModifier.fillMaxWidth().defaultWeight().background(cp(Card)).cornerRadius(14.dp).padding(12.dp),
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

            if (newsCount > 0 && data.news.isNotEmpty()) {
                Column(modifier = GlanceModifier.fillMaxWidth().padding(top = if (compact) 6.dp else 10.dp)) {
                    if (!compact) {
                        Text(
                            text = "NAJWAŻNIEJSZE INFORMACJE",
                            style = TextStyle(color = cp(TextMain), fontSize = 13.sp, fontWeight = FontWeight.Bold),
                            maxLines = 1
                        )
                        Spacer(GlanceModifier.height(2.dp))
                    }
                    data.news.take(newsCount).forEach { item ->
                        NewsRow(item)
                    }
                }
            }

            if (showAnalysis) {
                Column(
                    modifier = GlanceModifier.fillMaxWidth().padding(top = 8.dp).background(cp(Card)).cornerRadius(14.dp).padding(10.dp)
                ) {
                    Text(
                        text = "ANALIZA AI",
                        style = TextStyle(color = cp(TextSoft), fontSize = 11.sp, fontWeight = FontWeight.Bold),
                        maxLines = 1
                    )
                    Spacer(GlanceModifier.height(4.dp))
                    Text(
                        text = data.analysisPl,
                        style = TextStyle(color = cp(TextMain), fontSize = 12.sp),
                        maxLines = 3
                    )
                }
            }

            if (showFooter) {
                Spacer(GlanceModifier.defaultWeight())
                Footer(data, compact)
            }
        }
    }
}

@Composable
private fun Header(data: RadarData?, narrow: Boolean, compact: Boolean) {
    Row(modifier = GlanceModifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Column(modifier = GlanceModifier.defaultWeight()) {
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
        Box(
            modifier = GlanceModifier
                .background(cp(if (open) Color(0xFF12301F) else Color(0xFF232A36)))
                .cornerRadius(12.dp)
                .padding(horizontal = 8.dp, vertical = 4.dp)
        ) {
            Text(
                text = data?.status ?: "—",
                style = TextStyle(
                    color = cp(if (open) Green else TextMuted),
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
    // Rozmiar napisu tendencji dobrany do szerokości karty, żeby "KONSOLIDACJA" nigdy nie łamało się w środku słowa.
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

    Row(modifier = GlanceModifier.fillMaxWidth()) {
        Column(
            modifier = GlanceModifier.defaultWeight().background(cp(Card)).cornerRadius(14.dp).padding(10.dp)
        ) {
            Text(
                text = if (cardWidth >= 150f) data.priceLabel else "US100 (NQ=F)",
                style = TextStyle(color = cp(TextMuted), fontSize = 11.sp, fontWeight = FontWeight.Medium),
                maxLines = 1
            )
            Spacer(GlanceModifier.height(4.dp))
            Text(
                text = data.pricePl,
                style = TextStyle(color = cp(TextMain), fontSize = priceSize, fontWeight = FontWeight.Bold),
                maxLines = 1
            )
            Text(
                text = data.changePl,
                style = TextStyle(color = cp(changeColor), fontSize = 12.sp, fontWeight = FontWeight.Medium),
                maxLines = 1
            )
        }
        Spacer(GlanceModifier.width(8.dp))
        Column(
            modifier = GlanceModifier.defaultWeight().background(cp(Card)).cornerRadius(14.dp).padding(10.dp)
        ) {
            Text(
                text = "TENDENCJA",
                style = TextStyle(color = cp(TextMuted), fontSize = 11.sp, fontWeight = FontWeight.Medium),
                maxLines = 1
            )
            Spacer(GlanceModifier.height(4.dp))
            Text(
                text = data.trendStatus,
                style = TextStyle(color = cp(trendColor(data.trendStatus)), fontSize = trendSize, fontWeight = FontWeight.Bold),
                maxLines = 1
            )
            Text(
                text = if (compact || cardWidth < 140f) data.trendBasis else data.trendBasis + (if (data.trendDetail.isNotBlank()) " · " + data.trendDetail else ""),
                style = TextStyle(color = cp(TextMuted), fontSize = 10.sp),
                maxLines = 1
            )
        }
    }
}

@Composable
private fun NewsRow(item: NewsItem) {
    val color = categoryColor(item.category)
    Row(modifier = GlanceModifier.fillMaxWidth().padding(vertical = 3.dp)) {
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
            Text(
                text = item.timePl + "  ·  Wpływ: " + item.impact + "/5",
                style = TextStyle(color = cp(TextMuted), fontSize = 10.sp),
                maxLines = 1
            )
        }
    }
}

@Composable
private fun Footer(data: RadarData, compact: Boolean) {
    Row(
        modifier = GlanceModifier.fillMaxWidth().padding(top = 6.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Text(
            text = if (data.updatedLabel.isNotBlank()) data.updatedLabel else "Aktualizacja: " + data.updatedTimePl + " (czas PL)",
            style = TextStyle(color = cp(TextMuted), fontSize = 11.sp),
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
