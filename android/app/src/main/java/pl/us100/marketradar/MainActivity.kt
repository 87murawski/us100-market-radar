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
import androidx.compose.foundation.Canvas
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
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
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
        CalendarScheduler.ensureChannel(this)
        CalendarScheduler.reschedule(this)
        // Bez pytania o zgodę na powiadomienia: alerty przychodzą przez aplikację ntfy.
        // Lokalne powiadomienia są opcjonalne i domyślnie wyłączone (zakładka Kalendarz).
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

private fun openUrl(context: android.content.Context, url: String) {
    if (url.startsWith("http")) {
        try {
            context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
        } catch (_: Exception) {
        }
    }
}

@Composable
fun RadarScreen() {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var data by remember { mutableStateOf(RadarRepository.cached(context)) }
    var history by remember { mutableStateOf(RadarRepository.cachedHistory(context)) }
    var calendar by remember { mutableStateOf(RadarRepository.cachedCalendar(context)) }
    var notifEnabled by remember { mutableStateOf(CalendarScheduler.notificationsEnabled(context)) }
    var localAlerts by remember { mutableStateOf(CalendarScheduler.localAlertsEnabled(context)) }
    val permissionLauncher = androidx.activity.compose.rememberLauncherForActivityResult(
        androidx.activity.result.contract.ActivityResultContracts.RequestPermission()
    ) { granted ->
        notifEnabled = granted || CalendarScheduler.notificationsEnabled(context)
        // zgoda dotyczy tylko opcjonalnych lokalnych powiadomień, które użytkownik sam włączył
        if (!granted) {
            CalendarScheduler.setLocalAlertsEnabled(context, false)
            localAlerts = false
        }
        CalendarScheduler.reschedule(context)
    }
    val onEnableNotifications: () -> Unit = {
        if (android.os.Build.VERSION.SDK_INT >= 33 && !CalendarScheduler.notificationsEnabled(context)) {
            permissionLauncher.launch(android.Manifest.permission.POST_NOTIFICATIONS)
        } else {
            context.startActivity(
                Intent(android.provider.Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                    .putExtra(android.provider.Settings.EXTRA_APP_PACKAGE, context.packageName)
            )
        }
    }
    var loading by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf(RadarRepository.lastError(context)) }
    var showSettings by remember { mutableStateOf(!RadarRepository.isConfigured(context)) }
    var urlText by remember { mutableStateOf(RadarRepository.getUrl(context)) }
    var tab by remember { mutableIntStateOf(0) }
    var dismissedVersion by remember { mutableIntStateOf(0) }
    var isResumed by remember { mutableStateOf(true) }

    // Po powrocie do aplikacji (np. po usunięciu wiadomości na widżecie) odświeżamy listę ukrytych.
    val lifecycleOwner = LocalLifecycleOwner.current
    DisposableEffect(lifecycleOwner) {
        val obs = LifecycleEventObserver { _, e ->
            if (e == Lifecycle.Event.ON_RESUME) {
                isResumed = true
                notifEnabled = CalendarScheduler.notificationsEnabled(context)
                localAlerts = CalendarScheduler.localAlertsEnabled(context)
                dismissedVersion++
                data = RadarRepository.cached(context)
            } else if (e == Lifecycle.Event.ON_PAUSE) {
                isResumed = false
            }
        }
        lifecycleOwner.lifecycle.addObserver(obs)
        onDispose { lifecycleOwner.lifecycle.removeObserver(obs) }
    }

    fun refresh() {
        if (loading) return
        loading = true
        scope.launch {
            val result = withContext(Dispatchers.IO) { RadarRepository.refresh(context) }
            result.onSuccess { data = it }
            error = RadarRepository.lastError(context)
            val h = withContext(Dispatchers.IO) { RadarRepository.refreshHistory(context) }
            if (h != null) history = h
            val c = withContext(Dispatchers.IO) { RadarRepository.refreshCalendar(context) }
            if (c != null) calendar = c
            CalendarScheduler.reschedule(context)
            loading = false
            RadarWidgetUpdater.updateAll(context)
        }
    }

    fun dismiss(id: String) {
        DismissedNews.dismiss(context, id)
        dismissedVersion++
        scope.launch { RadarWidgetUpdater.updateAll(context) }
    }

    fun restoreAll() {
        DismissedNews.restoreAll(context)
        dismissedVersion++
        scope.launch { RadarWidgetUpdater.updateAll(context) }
    }

    fun restoreOne(id: String) {
        DismissedNews.restore(context, id)
        dismissedVersion++
        scope.launch { RadarWidgetUpdater.updateAll(context) }
    }

    LaunchedEffect(Unit) {
        if (RadarRepository.isConfigured(context)) refresh()
    }

    // Gdy aplikacja jest otwarta na ekranie: co 30 s bezpośrednia cena i trend NQ=F, co 3 min pełne odświeżenie.
    LaunchedEffect(isResumed) {
        if (!isResumed) return@LaunchedEffect
        var tick = 0
        while (true) {
            delay(30_000L)
            tick++
            if (tick % 6 == 0) {
                refresh()
            } else if (!loading) {
                val liveRes = withContext(Dispatchers.IO) { RadarRepository.refreshLivePrice(context) }
                liveRes.onSuccess { data = it }
                error = RadarRepository.lastError(context)
                RadarWidgetUpdater.updateAll(context)
            }
        }
    }

    val dismissed = remember(dismissedVersion) { DismissedNews.ids(context) }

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
                Spacer(Modifier.height(12.dp))
                Tabs(tab) { tab = it }
                Spacer(Modifier.height(14.dp))
            }

            if (tab == 0) {
                item {
                    TopCards(data)
                    if (data?.priceStale == true) {
                        Spacer(Modifier.height(8.dp))
                        Text(
                            text = "Rynek jest otwarty, ale notowanie jest nieaktualne (" + (data?.priceFreshnessPl ?: "") + "). Stuknij ⟳ Odśwież.",
                            color = Amber,
                            fontSize = 12.sp
                        )
                    }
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
                    Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Text(
                            text = "NAJWAŻNIEJSZE INFORMACJE",
                            color = TextMain,
                            fontSize = 15.sp,
                            fontWeight = FontWeight.Bold,
                            letterSpacing = 0.8.sp,
                            modifier = Modifier.weight(1f)
                        )
                        if (dismissed.isNotEmpty()) {
                            Text(
                                text = "Przywróć ukryte (" + dismissed.size + ")",
                                color = Green,
                                fontSize = 12.sp,
                                fontWeight = FontWeight.SemiBold,
                                modifier = Modifier
                                    .clip(RoundedCornerShape(8.dp))
                                    .clickable { restoreAll() }
                                    .padding(horizontal = 6.dp, vertical = 4.dp)
                            )
                        }
                    }
                    Spacer(Modifier.height(6.dp))
                }

                val news = (data?.news ?: emptyList()).filter { it.id !in dismissed }
                if (news.isEmpty()) {
                    item {
                        Text(
                            text = when {
                                loading -> "Pobieranie danych…"
                                (data?.news?.isNotEmpty() == true) -> "Wszystkie wiadomości zostały ukryte. Użyj „Przywróć ukryte”, aby je zobaczyć."
                                else -> "Brak nowych ważnych wydarzeń dla US100."
                            },
                            color = TextMuted,
                            fontSize = 13.sp,
                            modifier = Modifier.padding(vertical = 12.dp)
                        )
                    }
                }
                items(news.take(20), key = { "n_" + it.id }) { item ->
                    NewsRowApp(item, onDismiss = { dismiss(item.id) }) { openUrl(context, item.url) }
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
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = data?.priceFreshnessPl?.ifBlank { data?.updatedLabel ?: "" } ?: "",
                                color = if (data?.priceStale == true) Amber else TextMuted,
                                fontSize = 12.sp
                            )
                            if (!data?.newsFreshnessPl.isNullOrBlank()) {
                                Text(
                                    text = data?.newsFreshnessPl ?: "",
                                    color = if (data?.newsStale == true) Amber else TextMuted,
                                    fontSize = 11.sp
                                )
                            }
                            if (!data?.phoneNewsLabel.isNullOrBlank()) {
                                Text(
                                    text = data?.phoneNewsLabel ?: "",
                                    color = TextMuted,
                                    fontSize = 11.sp
                                )
                            }
                        }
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
                        text = "Ceny ^NDX, QQQ i NQ=F pochodzą z Yahoo Finance i nie są cenami US100 na XTB. To nie jest rekomendacja inwestycyjna.",
                        color = Color(0xFF6B7280),
                        fontSize = 11.sp
                    )
                    Spacer(Modifier.height(24.dp))
                }
            } else if (tab == 1) {
                item {
                    Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Text(
                            text = "HISTORIA WIADOMOŚCI",
                            color = TextMain,
                            fontSize = 15.sp,
                            fontWeight = FontWeight.Bold,
                            letterSpacing = 0.8.sp,
                            modifier = Modifier.weight(1f)
                        )
                        if (dismissed.isNotEmpty()) {
                            Text(
                                text = "Przywróć ukryte (" + dismissed.size + ")",
                                color = Green,
                                fontSize = 12.sp,
                                fontWeight = FontWeight.SemiBold,
                                modifier = Modifier
                                    .clip(RoundedCornerShape(8.dp))
                                    .clickable { restoreAll() }
                                    .padding(horizontal = 6.dp, vertical = 4.dp)
                            )
                        }
                    }
                    Spacer(Modifier.height(4.dp))
                    Text(
                        text = "Wiadomości z ostatnich 30 dni, pogrupowane według dni. Są tu także wiadomości ukryte przyciskiem ✕.",
                        color = TextMuted,
                        fontSize = 12.sp
                    )
                    Spacer(Modifier.height(10.dp))
                }
                val days = history?.days ?: emptyList()
                if (days.isEmpty()) {
                    item {
                        Text(
                            text = if (loading) "Pobieranie historii…" else "Historia pojawi się po pierwszym pobraniu danych.",
                            color = TextMuted,
                            fontSize = 13.sp,
                            modifier = Modifier.padding(vertical = 12.dp)
                        )
                    }
                }
                days.forEach { day ->
                    item(key = "d_" + day.date) {
                        DayHeader(day)
                    }
                    items(day.items, key = { "h_" + day.date + "_" + it.id }) { h ->
                        HistoryRow(
                            item = h,
                            hidden = h.id in dismissed,
                            onRestore = { restoreOne(h.id) },
                            onClick = { openUrl(context, h.url) }
                        )
                    }
                }
                item {
                    Spacer(Modifier.height(12.dp))
                    Text(text = history?.updatedLabel ?: "", color = TextMuted, fontSize = 12.sp)
                    Spacer(Modifier.height(24.dp))
                }
            } else {
                item {
                    Text(
                        text = "KALENDARZ MAKRO (USA)",
                        color = TextMain,
                        fontSize = 15.sp,
                        fontWeight = FontWeight.Bold,
                        letterSpacing = 0.8.sp
                    )
                    Spacer(Modifier.height(4.dp))
                    Text(
                        text = "Godziny w czasie polskim. Podsumowanie w dni sesyjne o 15:15 i przypomnienia ok. 15 minut przed ważnymi danymi przychodzą przez ntfy.",
                        color = TextMuted,
                        fontSize = 12.sp
                    )
                    Spacer(Modifier.height(8.dp))
                    Text(
                        text = if (localAlerts)
                            "Dodatkowe powiadomienia w telefonie: włączone (mogą dublować ntfy) – stuknij, aby wyłączyć"
                        else
                            "Dodatkowe powiadomienia w telefonie: wyłączone – stuknij, aby włączyć",
                        color = if (localAlerts) Amber else TextMuted,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.SemiBold,
                        modifier = Modifier
                            .clip(RoundedCornerShape(8.dp))
                            .clickable {
                                if (localAlerts) {
                                    CalendarScheduler.setLocalAlertsEnabled(context, false)
                                    localAlerts = false
                                } else {
                                    CalendarScheduler.setLocalAlertsEnabled(context, true)
                                    localAlerts = true
                                    if (!CalendarScheduler.notificationsEnabled(context)) onEnableNotifications()
                                }
                            }
                            .padding(vertical = 6.dp)
                    )
                    Spacer(Modifier.height(6.dp))
                }
                val events = calendar?.events ?: emptyList()
                if (events.isEmpty()) {
                    item {
                        Text(
                            text = if (loading) "Pobieranie kalendarza…" else "Kalendarz pojawi się po pobraniu danych.",
                            color = TextMuted,
                            fontSize = 13.sp,
                            modifier = Modifier.padding(vertical = 12.dp)
                        )
                    }
                }
                var lastDay = ""
                events.forEach { ev ->
                    if (ev.date != lastDay) {
                        lastDay = ev.date
                        item(key = "cd_" + ev.date) {
                            Text(
                                text = ev.datePl.uppercase(),
                                color = Amber,
                                fontSize = 12.sp,
                                fontWeight = FontWeight.Bold,
                                modifier = Modifier.padding(top = 10.dp, bottom = 4.dp)
                            )
                        }
                    }
                    item(key = "ce_" + ev.id) {
                        CalendarRow(ev)
                    }
                }
                item {
                    Spacer(Modifier.height(12.dp))
                    Text(text = calendar?.updatedLabel ?: "", color = TextMuted, fontSize = 12.sp)
                    Spacer(Modifier.height(4.dp))
                    Text(
                        text = "Źródła: Forex Factory, BEA, Census Bureau, Rezerwa Federalna, harmonogram BLS. Terminy mogą się zmienić.",
                        color = Color(0xFF6B7280),
                        fontSize = 11.sp
                    )
                    Spacer(Modifier.height(24.dp))
                }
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
                    if (dismissed.isNotEmpty()) {
                        Spacer(Modifier.height(12.dp))
                        TextButton(onClick = { restoreAll() }) {
                            Text("Przywróć ukryte wiadomości (" + dismissed.size + ")", color = Green)
                        }
                    }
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
private fun Tabs(selected: Int, onSelect: (Int) -> Unit) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(CardBg)
            .border(1.dp, Border, RoundedCornerShape(12.dp))
            .padding(4.dp)
    ) {
        listOf("RADAR", "HISTORIA", "KALENDARZ").forEachIndexed { i, label ->
            val active = i == selected
            Box(
                modifier = Modifier
                    .weight(1f)
                    .clip(RoundedCornerShape(9.dp))
                    .background(if (active) Color(0xFF232A36) else Color.Transparent)
                    .clickable { onSelect(i) }
                    .padding(vertical = 8.dp),
                contentAlignment = Alignment.Center
            ) {
                Text(
                    text = label,
                    color = if (active) TextMain else TextMuted,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Bold,
                    letterSpacing = 0.8.sp
                )
            }
        }
    }
}

@Composable
private fun DayHeader(day: HistoryDay) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(top = 10.dp, bottom = 4.dp)
            .clip(RoundedCornerShape(12.dp))
            .background(CardBg)
            .border(1.dp, Border, RoundedCornerShape(12.dp))
            .padding(12.dp)
    ) {
        Text(text = day.datePl.uppercase(), color = Amber, fontSize = 12.sp, fontWeight = FontWeight.Bold, letterSpacing = 0.6.sp)
        if (day.headlinePl.isNotBlank()) {
            Spacer(Modifier.height(4.dp))
            Text(text = day.headlinePl, color = TextMain, fontSize = 15.sp, fontWeight = FontWeight.Bold, lineHeight = 20.sp)
        }
    }
}

@Composable
private fun HistoryRow(item: HistoryItem, hidden: Boolean, onRestore: () -> Unit, onClick: () -> Unit) {
    val color = when (item.category) {
        "WAŻNE", "NAGŁY RUCH" -> Red
        "MAKRO" -> Blue
        else -> Orange
    }
    Row(
        modifier = Modifier.fillMaxWidth().clickable { onClick() }.padding(vertical = 9.dp),
        verticalAlignment = Alignment.Top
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
            Text(text = item.titlePl, color = if (hidden) TextSoft else TextMain, fontSize = 14.sp, fontWeight = FontWeight.Bold, lineHeight = 18.sp)
            if (item.summaryPl.isNotBlank()) {
                Spacer(Modifier.height(3.dp))
                Text(text = item.summaryPl, color = TextSoft, fontSize = 12.sp, lineHeight = 16.sp)
            }
            Spacer(Modifier.height(4.dp))
            Text(
                text = listOf(item.datetimePl, item.source, "Wpływ: " + item.impact + "/5").filter { it.isNotBlank() }.joinToString(" · ") +
                    (if (hidden) " · ukryta" else ""),
                color = TextMuted,
                fontSize = 11.sp
            )
            Spacer(Modifier.height(3.dp))
            SentimentBadge(item.sentimentPl)
        }
        if (hidden) {
            Spacer(Modifier.width(6.dp))
            Text(
                text = "Przywróć",
                color = Green,
                fontSize = 12.sp,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier
                    .clip(RoundedCornerShape(8.dp))
                    .clickable { onRestore() }
                    .padding(horizontal = 6.dp, vertical = 6.dp)
            )
        }
    }
    Box(modifier = Modifier.fillMaxWidth().height(1.dp).background(Border.copy(alpha = 0.6f)))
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
        val stale = data?.priceStale == true
        val badgeBg = when {
            open && stale -> Amber.copy(alpha = 0.18f)
            open -> Green.copy(alpha = 0.15f)
            else -> Color(0xFF9CA3AF).copy(alpha = 0.15f)
        }
        val badgeFg = when {
            open && stale -> Amber
            open -> Green
            else -> TextMuted
        }
        Box(
            modifier = Modifier
                .clip(RoundedCornerShape(50))
                .background(badgeBg)
                .padding(horizontal = 10.dp, vertical = 5.dp)
        ) {
            Text(
                text = data?.status ?: "—",
                color = badgeFg,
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

/** Strzałka bieżącego ruchu (5m, ok. 90 min) z podpisem "teraz": zielona w górę, pomarańczowa w bok, czerwona w dół. */
@Composable
private fun MoveNowBadge(move: String) {
    val color = when (move) {
        CurrentMove.UP -> Green
        CurrentMove.DOWN -> Red
        else -> Orange
    }
    val desc = when (move) {
        CurrentMove.UP -> "Teraz: ruch w górę"
        CurrentMove.DOWN -> "Teraz: ruch w dół"
        else -> "Teraz: konsolidacja"
    }
    Row(
        modifier = Modifier
            .clip(RoundedCornerShape(50))
            .background(color.copy(alpha = 0.14f))
            .padding(start = 7.dp, end = 9.dp, top = 3.dp, bottom = 3.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Canvas(
            modifier = Modifier
                .size(18.dp)
                .semantics { contentDescription = desc }
        ) {
            val w = size.width
            val h = size.height
            val stroke = w * 0.14f
            val path = Path()
            when (move) {
                CurrentMove.UP -> {
                    drawLine(color, Offset(w * 0.5f, h * 0.88f), Offset(w * 0.5f, h * 0.30f), stroke, StrokeCap.Round)
                    path.moveTo(w * 0.5f, h * 0.08f)
                    path.lineTo(w * 0.88f, h * 0.46f)
                    path.lineTo(w * 0.12f, h * 0.46f)
                }
                CurrentMove.DOWN -> {
                    drawLine(color, Offset(w * 0.5f, h * 0.12f), Offset(w * 0.5f, h * 0.70f), stroke, StrokeCap.Round)
                    path.moveTo(w * 0.5f, h * 0.92f)
                    path.lineTo(w * 0.88f, h * 0.54f)
                    path.lineTo(w * 0.12f, h * 0.54f)
                }
                else -> {
                    drawLine(color, Offset(w * 0.12f, h * 0.5f), Offset(w * 0.70f, h * 0.5f), stroke, StrokeCap.Round)
                    path.moveTo(w * 0.92f, h * 0.5f)
                    path.lineTo(w * 0.54f, h * 0.12f)
                    path.lineTo(w * 0.54f, h * 0.88f)
                }
            }
            path.close()
            drawPath(path, color)
        }
        Spacer(Modifier.width(5.dp))
        Text(
            text = CurrentMove.LABEL,
            color = color,
            fontSize = 12.sp,
            fontWeight = FontWeight.Bold,
            maxLines = 1,
            softWrap = false
        )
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
                maxLines = 2
            )
            val liveQqq = data?.liveQqqLabel ?: ""
            if (liveQqq.isNotBlank()) {
                Spacer(Modifier.height(4.dp))
                val lp = data?.liveQqqChangePct ?: 0.0
                Text(
                    text = liveQqq,
                    color = if (lp > 0) Green else if (lp < 0) Red else TextMuted,
                    fontSize = 12.sp,
                    fontWeight = FontWeight.Bold,
                    maxLines = 2
                )
                val l15 = data?.liveQqq15mLabel ?: ""
                if (l15.isNotBlank()) {
                    Text(
                        text = l15,
                        color = TextMuted,
                        fontSize = 11.sp,
                        maxLines = 1
                    )
                }
            }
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
                text = if (data?.priceStale == true) "TENDENCJA · STARA" else "TENDENCJA",
                color = if (data?.priceStale == true) Amber else TextMuted,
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
            val moveNow = data?.moveNowStatus ?: ""
            if (CurrentMove.isValid(moveNow)) {
                Spacer(Modifier.height(6.dp))
                MoveNowBadge(moveNow)
            }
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
private fun NewsRowApp(item: NewsItem, onDismiss: (() -> Unit)?, onClick: () -> Unit) {
    val color = when (item.category) {
        "WAŻNE" -> Red
        "MAKRO" -> Blue
        else -> Orange
    }
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clickable { onClick() }
            .padding(vertical = 10.dp),
        verticalAlignment = Alignment.Top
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
            Spacer(Modifier.height(4.dp))
            SentimentBadge(item.sentimentPl)
        }
        if (onDismiss != null) {
            Spacer(Modifier.width(6.dp))
            Box(
                modifier = Modifier
                    .size(34.dp)
                    .clip(CircleShape)
                    .background(CardBg)
                    .border(1.dp, Border, CircleShape)
                    .clickable { onDismiss() },
                contentAlignment = Alignment.Center
            ) {
                Text(text = "✕", color = TextSoft, fontSize = 15.sp)
            }
        }
    }
    Box(modifier = Modifier.fillMaxWidth().height(1.dp).background(Border.copy(alpha = 0.6f)))
}

fun sentimentColor(label: String): Color = when (label) {
    "KORZYSTNA" -> Green
    "NIEKORZYSTNA" -> Red
    else -> TextMuted
}

@Composable
fun SentimentBadge(label: String) {
    val c = sentimentColor(label)
    Box(
        modifier = Modifier
            .clip(RoundedCornerShape(6.dp))
            .background(c.copy(alpha = 0.16f))
            .padding(horizontal = 6.dp, vertical = 2.dp)
    ) {
        Text(text = sentimentText(label), color = c, fontSize = 11.sp, fontWeight = FontWeight.SemiBold, maxLines = 1)
    }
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
        val staleAi = data?.newsStale == true
        Text(
            text = if (staleAi) "ANALIZA AI · NIEAKTUALNA (" + (data?.newsFreshnessPl ?: "") + ")" else "ANALIZA AI",
            color = if (staleAi) Amber else Color(0xFFD1D5DB),
            fontSize = 13.sp,
            fontWeight = FontWeight.Bold,
            letterSpacing = 0.8.sp
        )
        Spacer(Modifier.height(8.dp))
        Text(
            text = data?.analysisPl?.ifBlank { "Analiza pojawi się po pierwszym pobraniu danych." } ?: "Analiza pojawi się po pierwszym pobraniu danych.",
            color = TextMain,
            fontSize = 14.sp,
            lineHeight = 20.sp
        )
        if (!data?.healthMessagePl.isNullOrBlank()) {
            Spacer(Modifier.height(10.dp))
            val checked = data?.healthCheckedAt ?: ""
            val checkedTime = if (checked.length >= 16) " (" + checked.substring(11, 16) + ")" else ""
            val healthy = data?.healthStatus == "ok"
            Text(
                text = (if (healthy) "Kontrola danych" + checkedTime + ": bez problemów."
                        else "Kontrola danych" + checkedTime + ": " + (data?.healthMessagePl ?: "")),
                color = when (data?.healthStatus) {
                    "error" -> Red
                    "warning" -> Amber
                    else -> TextMuted
                },
                fontSize = 12.sp,
                lineHeight = 17.sp
            )
        }
    }
}

@Composable
private fun CalendarRow(ev: CalendarEvent) {
    val color = when (ev.importance) {
        "wysoka" -> Red
        "święto" -> TextMuted
        else -> Amber
    }
    Row(
        modifier = Modifier.fillMaxWidth().padding(vertical = 8.dp),
        verticalAlignment = Alignment.Top
    ) {
        Column(modifier = Modifier.width(62.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Text(text = ev.hourPl, color = TextMain, fontSize = 15.sp, fontWeight = FontWeight.Bold)
            Text(text = ev.importance, color = color, fontSize = 10.sp, fontWeight = FontWeight.Bold)
        }
        Spacer(Modifier.width(10.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(text = ev.titlePl, color = TextMain, fontSize = 14.sp, fontWeight = FontWeight.Bold, lineHeight = 18.sp)
            val extra = listOf(
                if (ev.forecast.isNotBlank()) "prognoza: " + ev.forecast else "",
                if (ev.previous.isNotBlank()) "poprzednio: " + ev.previous else "",
                if (ev.reminder) "przypomnienie 15 min wcześniej" else ""
            ).filter { it.isNotBlank() }.joinToString(" · ")
            if (extra.isNotBlank()) {
                Spacer(Modifier.height(2.dp))
                Text(text = extra, color = TextMuted, fontSize = 11.sp)
            }
        }
    }
    Box(modifier = Modifier.fillMaxWidth().height(1.dp).background(Border.copy(alpha = 0.6f)))
}
