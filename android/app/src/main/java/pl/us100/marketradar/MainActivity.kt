package pl.us100.marketradar

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.appwidget.updateAll
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private val Bg = Color(0xFF0A0D12)
private val CardBg = Color(0xFF141922)
private val Border = Color(0xFF232A36)
private val TextMain = Color(0xFFF3F4F6)
private val TextMuted = Color(0xFF9CA3AF)
private val TextSoft = Color(0xFFC3C8D1)
private val Green = Color(0xFF22C55E)
private val Red = Color(0xFFEF4444)
private val Amber = Color(0xFFF59E0B)
private val Orange = Color(0xFFF97316)
private val Blue = Color(0xFF3B82F6)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        RadarRefreshWorker.schedulePeriodic(this)
        setContent {
            MaterialTheme(
                colorScheme = darkColorScheme(
                    background = Bg,
                    surface = CardBg,
                    primary = Green,
                    onBackground = TextMain,
                    onSurface = TextMain,
                )
            ) {
                RadarScreen()
            }
        }
    }
}

@Composable
fun RadarScreen() {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var data by remember { mutableStateOf(RadarRepository.cached(context)) }
    var loading by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf(RadarRepository.lastError(context)) }
    var showSettings by remember { mutableStateOf(!RadarRepository.isConfigured(context)) }
    var urlText by remember { mutableStateOf(RadarRepository.getUrl(context)) }

    fun refresh() {
        if (loading) return
        loading = true
        scope.launch {
            val result = withContext(Dispatchers.IO) { RadarRepository.refresh(context) }
            result.onSuccess { data = it }
            error = RadarRepository.lastError(context)
            loading = false
            try {
                RadarWidget().updateAll(context)
            } catch (_: Exception) {
            }
        }
    }

    LaunchedEffect(Unit) {
        if (RadarRepository.isConfigured(context)) refresh()
    }

    Box(modifier = Modifier.fillMaxSize().background(Bg)) {
        LazyColumn(
            modifier = Modifier.fillMaxSize().systemBarsPadding().padding(horizontal = 14.dp),
            verticalArrangement = Arrangement.spacedBy(0.dp)
        ) {
            item {
                Spacer(Modifier.height(12.dp))
                HeaderBar(
                    data = data,
                    loading = loading,
                    onRefresh = { refresh() },
                    onSettings = {
                        urlText = RadarRepository.getUrl(context)
                        showSettings = true
                    }
                )
                Spacer(Modifier.height(14.dp))
                TopCards(data)
                if (error != null) {
                    Spacer(Modifier.height(10.dp))
                    Text(text = error ?: "", color = Amber, fontSize = 12.sp)
                }
                if (!RadarRepository.isConfigured(context)) {
                    Spacer(Modifier.height(10.dp))
                    Text(
                        text = "Otwórz ⚙ Ustawienia i wklej adres radar.json ze swojego GitHub Pages.",
                        color = Amber,
                        fontSize = 13.sp
                    )
                }
                Spacer(Modifier.height(20.dp))
                Text(
                    text = "NAJWAŻNIEJSZE INFORMACJE",
                    color = TextMain,
                    fontSize = 15.sp,
                    fontWeight = FontWeight.Bold,
                    letterSpacing = 0.8.sp
                )
                Spacer(Modifier.height(6.dp))
            }

            val news = data?.news ?: emptyList()
            if (news.isEmpty()) {
                item {
                    Text(
                        text = if (loading) "Pobieranie danych…" else "Brak informacji do wyświetlenia.",
                        color = TextMuted,
                        fontSize = 13.sp,
                        modifier = Modifier.padding(vertical = 12.dp)
                    )
                }
            }
            items(news.take(20)) { item ->
                NewsRowApp(item) {
                    if (item.url.startsWith("http")) {
                        try {
                            context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(item.url)))
                        } catch (_: Exception) {
                        }
                    }
                }
            }

            item {
                Spacer(Modifier.height(16.dp))
                AnalysisCard(data)
                Spacer(Modifier.height(12.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = data?.updatedLabel ?: "",
                        color = TextMuted,
                        fontSize = 12.sp
                    )
                    Text(
                        text = if (loading) "Odświeżanie…" else "⟳ Odśwież",
                        color = TextSoft,
                        fontSize = 13.sp,
                        modifier = Modifier
                            .clip(RoundedCornerShape(10.dp))
                            .clickable { refresh() }
                            .padding(horizontal = 8.dp, vertical = 6.dp)
                    )
                }
                Spacer(Modifier.height(8.dp))
                Text(
                    text = "Cena kontraktu futures NQ=F (Yahoo Finance) – może różnić się od ceny US100 na XTB. To nie jest rekomendacja inwestycyjna.",
                    color = Color(0xFF6B7280),
                    fontSize = 11.sp
                )
                Spacer(Modifier.height(24.dp))
            }
        }
    }

    if (showSettings) {
        AlertDialog(
            onDismissRequest = { showSettings = false },
            containerColor = CardBg,
            title = { Text("Ustawienia", color = TextMain, fontWeight = FontWeight.Bold) },
            text = {
                Column {
                    Text(
                        text = "Wklej adres pliku radar.json ze swojego GitHub Pages, np.:\nhttps://twoj-login.github.io/us100-market-radar/radar.json",
                        color = TextSoft,
                        fontSize = 13.sp
                    )
                    Spacer(Modifier.height(10.dp))
                    OutlinedTextField(
                        value = urlText,
                        onValueChange = { urlText = it },
                        singleLine = false,
                        label = { Text("Adres radar.json") },
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedTextColor = TextMain,
                            unfocusedTextColor = TextMain,
                            focusedBorderColor = Green,
                            unfocusedBorderColor = Border,
                            focusedLabelColor = Green,
                            unfocusedLabelColor = TextMuted,
                            cursorColor = Green,
                        )
                    )
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    RadarRepository.setUrl(context, urlText)
                    showSettings = false
                    refresh()
                }) { Text("Zapisz i odśwież", color = Green, fontWeight = FontWeight.Bold) }
            },
            dismissButton = {
                TextButton(onClick = { showSettings = false }) { Text("Anuluj", color = TextMuted) }
            }
        )
    }
}

@Composable
private fun HeaderBar(data: RadarData?, loading: Boolean, onRefresh: () -> Unit, onSettings: () -> Unit) {
    Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = "US100 MARKET RADAR",
                color = TextMain,
                fontSize = 17.sp,
                fontWeight = FontWeight.ExtraBold,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis
            )
            Text(
                text = "AI MARKET INTELLIGENCE",
                color = TextMuted,
                fontSize = 11.sp,
                letterSpacing = 1.5.sp,
                maxLines = 1
            )
        }
        val open = data?.marketOpen == true
        Box(
            modifier = Modifier
                .clip(RoundedCornerShape(50))
                .background(if (open) Green.copy(alpha = 0.15f) else Color(0xFF9CA3AF).copy(alpha = 0.15f))
                .padding(horizontal = 10.dp, vertical = 5.dp)
        ) {
            Text(
                text = data?.status ?: "—",
                color = if (open) Green else TextMuted,
                fontSize = 12.sp,
                fontWeight = FontWeight.Bold,
                maxLines = 1
            )
        }
        Spacer(Modifier.width(8.dp))
        RoundIcon(if (loading) "…" else "⟳", onRefresh)
        Spacer(Modifier.width(6.dp))
        RoundIcon("⚙", onSettings)
    }
}

@Composable
private fun RoundIcon(symbol: String, onClick: () -> Unit) {
    Box(
        modifier = Modifier
            .size(36.dp)
            .clip(CircleShape)
            .background(CardBg)
            .border(1.dp, Border, CircleShape)
            .clickable { onClick() },
        contentAlignment = Alignment.Center
    ) {
        Text(text = symbol, color = TextMain, fontSize = 18.sp)
    }
}

@Composable
private fun TopCards(data: RadarData?) {
    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Column(
            modifier = Modifier
                .weight(1f)
                .clip(RoundedCornerShape(16.dp))
                .background(CardBg)
                .border(1.dp, Border, RoundedCornerShape(16.dp))
                .padding(14.dp)
        ) {
            Text(
                text = data?.priceLabel ?: "US100 (NQ=F · nie XTB)",
                color = TextMuted,
                fontSize = 12.sp,
                fontWeight = FontWeight.SemiBold,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis
            )
            Spacer(Modifier.height(8.dp))
            Text(
                text = data?.pricePl ?: "—",
                color = TextMain,
                fontSize = 28.sp,
                fontWeight = FontWeight.ExtraBold,
                maxLines = 1
            )
            Spacer(Modifier.height(4.dp))
            val pct = data?.changePct ?: 0.0
            Text(
                text = data?.changePl ?: "",
                color = if (pct > 0) Green else if (pct < 0) Red else TextMuted,
                fontSize = 13.sp,
                fontWeight = FontWeight.SemiBold,
                maxLines = 1
            )
        }
        Column(
            modifier = Modifier
                .weight(1f)
                .clip(RoundedCornerShape(16.dp))
                .background(CardBg)
                .border(1.dp, Border, RoundedCornerShape(16.dp))
                .padding(14.dp)
        ) {
            Text(
                text = "TENDENCJA",
                color = TextMuted,
                fontSize = 12.sp,
                fontWeight = FontWeight.SemiBold,
                maxLines = 1
            )
            Spacer(Modifier.height(10.dp))
            val status = data?.trendStatus ?: "—"
            val color = when (status) {
                "WZROSTOWY" -> Green
                "SPADKOWY" -> Red
                else -> Amber
            }
            // autoSize-like: mniejsza czcionka na wąskich ekranach, zawsze jedna linia
            Text(
                text = status,
                color = color,
                fontSize = if (status.length > 9) 19.sp else 22.sp,
                fontWeight = FontWeight.ExtraBold,
                maxLines = 1,
                softWrap = false,
                overflow = TextOverflow.Clip
            )
            Spacer(Modifier.height(6.dp))
            val basis = data?.trendBasis ?: "15m · EMA20/50 + RSI"
            val detail = data?.trendDetail ?: ""
            Text(
                text = if (detail.isNotBlank()) basis + "\n" + detail else basis,
                color = TextMuted,
                fontSize = 11.sp,
                maxLines = 2
            )
        }
    }
}

@Composable
private fun NewsRowApp(item: NewsItem, onClick: () -> Unit) {
    val color = when (item.category) {
        "WAŻNE" -> Red
        "MAKRO" -> Blue
        else -> Orange
    }
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clickable { onClick() }
            .padding(vertical = 10.dp)
    ) {
        Box(
            modifier = Modifier
                .width(62.dp)
                .clip(RoundedCornerShape(8.dp))
                .background(color.copy(alpha = 0.18f))
                .padding(vertical = 4.dp),
            contentAlignment = Alignment.Center
        ) {
            Text(text = item.category, color = color, fontSize = 11.sp, fontWeight = FontWeight.Bold, maxLines = 1)
        }
        Spacer(Modifier.width(10.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(text = item.titlePl, color = TextMain, fontSize = 15.sp, fontWeight = FontWeight.Bold, lineHeight = 19.sp)
            if (item.summaryPl.isNotBlank()) {
                Spacer(Modifier.height(3.dp))
                Text(text = item.summaryPl, color = TextSoft, fontSize = 13.sp, lineHeight = 17.sp)
            }
            Spacer(Modifier.height(5.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    text = listOf(item.timePl, item.source).filter { it.isNotBlank() }.joinToString(" · "),
                    color = TextMuted,
                    fontSize = 12.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f, fill = false)
                )
                Spacer(Modifier.width(8.dp))
                Box(
                    modifier = Modifier
                        .clip(RoundedCornerShape(6.dp))
                        .border(1.dp, Border, RoundedCornerShape(6.dp))
                        .padding(horizontal = 6.dp, vertical = 1.dp)
                ) {
                    Text(text = "Wpływ: " + item.impact + "/5", color = TextMuted, fontSize = 11.sp, maxLines = 1)
                }
            }
        }
    }
    Box(modifier = Modifier.fillMaxWidth().height(1.dp).background(Border.copy(alpha = 0.6f)))
}

@Composable
private fun AnalysisCard(data: RadarData?) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(CardBg)
            .border(1.dp, Border, RoundedCornerShape(16.dp))
            .padding(14.dp)
    ) {
        Text(text = "ANALIZA AI", color = Color(0xFFD1D5DB), fontSize = 13.sp, fontWeight = FontWeight.Bold, letterSpacing = 0.8.sp)
        Spacer(Modifier.height(8.dp))
        Text(
            text = data?.analysisPl?.ifBlank { "Analiza pojawi się po pierwszym pobraniu danych." } ?: "Analiza pojawi się po pierwszym pobraniu danych.",
            color = TextMain,
            fontSize = 14.sp,
            lineHeight = 20.sp
        )
    }
}
