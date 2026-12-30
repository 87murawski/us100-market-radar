package pl.us100.marketradar

import java.time.DayOfWeek
import java.time.Duration
import java.time.Instant
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

data class MarketStatus(
    val open: Boolean,
    val stale: Boolean,
    val badgeApp: String,
    val badgeWidget: String,
    val reasonPl: String,
    val priceAgeMinutes: Long?,
)

/**
 * Harmonogram kontraktów CME Globex na indeksy USA (NQ=F) liczony lokalnie na telefonie
 * w strefie America/New_York (automatyczna zmiana czasu letniego/zimowego DST).
 */
object MarketSchedule {
    val NEW_YORK: ZoneId = ZoneId.of("America/New_York")
    val WARSAW: ZoneId = ZoneId.of("Europe/Warsaw")

    private val DAY_FMT: DateTimeFormatter = DateTimeFormatter.ofPattern("yyyy-MM-dd")
    private val TIME_PL: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm")
    private val DATE_TIME_PL: DateTimeFormatter = DateTimeFormatter.ofPattern("dd.MM HH:mm")

    /** Próg uznania notowania za przestarzałe przy otwartym rynku (Yahoo CME ma ok. 10 min opóźnienia). */
    const val PRICE_STALE_MINUTES = 25L

    const val NQ_DELAYED_LABEL = "US100 (NQ=F · opóźnienie ok. 10 min · nie XTB)"
    const val NQ_CLOSED_LABEL = "US100 (NQ=F · ostatnie notowanie · nie XTB)"
    const val NQ_CHANGE_REF = "vs poprzednie rozliczenie NQ=F"
    const val NDX_CHANGE_REF = "vs zamknięcie ^NDX"
    const val QQQ_CHANGE_REF = "zmiana QQQ vs zamknięcie QQQ"

    /** Próg uznania wiadomości z serwera za opóźnione przy otwartym rynku. */
    const val NEWS_STALE_MINUTES = 35L

    private val CME_FULL_HOLIDAYS = setOf(
        "2026-01-01", "2026-04-03", "2026-12-25",
        "2027-01-01", "2027-03-26", "2027-12-24",
        "2028-01-01", "2028-04-14", "2028-12-25",
    )

    // Wcześniejsze zamknięcie CME o 13:15 ET (dzień po Święcie Dziękczynienia, Wigilia)
    private val CME_EARLY_CLOSE_1315 = setOf(
        "2026-11-27", "2026-12-24",
        "2027-11-26",
        "2028-11-24",
    )

    // Wcześniejsze zamknięcie CME o 13:00 ET (święta federalne USA)
    private val CME_EARLY_CLOSE_1300 = setOf(
        "2026-01-19", "2026-02-16", "2026-05-25", "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26",
        "2027-01-18", "2027-02-15", "2027-05-31", "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25",
        "2028-01-17", "2028-02-21", "2028-05-29", "2028-06-19", "2028-07-04", "2028-09-04", "2028-11-23",
    )

    fun isMarketOpen(now: Instant = Instant.now()): Boolean = closedReason(now) == null

    /** Zwraca powód zamknięcia po polsku albo null, jeśli rynek CME jest otwarty. */
    fun closedReason(now: Instant = Instant.now()): String? {
        val ny = now.atZone(NEW_YORK)
        val wd = ny.dayOfWeek
        val minutes = ny.hour * 60 + ny.minute
        val day = DAY_FMT.format(ny)

        if (day in CME_FULL_HOLIDAYS) return "Święto CME"
        if (minutes >= 18 * 60 && DAY_FMT.format(ny.toLocalDate().plusDays(1)) in CME_FULL_HOLIDAYS) return "Święto CME"
        if (wd == DayOfWeek.SATURDAY) return "Weekend"
        if (wd == DayOfWeek.SUNDAY && minutes < 18 * 60) return "Weekend (otwarcie 18:00 ET)"
        if (wd == DayOfWeek.FRIDAY && minutes >= 17 * 60) return "Weekend"
        // wersja 1.12: po skróconej sesji rynek jest już zamknięty, więc 17:00-18:00 ET to nie zwykła przerwa
        if (minutes in (17 * 60) until (18 * 60)) {
            val tomorrow = DAY_FMT.format(ny.toLocalDate().plusDays(1))
            if (tomorrow in CME_FULL_HOLIDAYS) return "Święto CME"
            return if (day in CME_EARLY_CLOSE_1315 || day in CME_EARLY_CLOSE_1300) "Skrócona sesja CME" else "Przerwa dobowa CME"
        }
        if (day in CME_EARLY_CLOSE_1315 && minutes >= 13 * 60 + 15) return "Skrócona sesja CME"
        if (day in CME_EARLY_CLOSE_1300 && minutes >= 13 * 60 && minutes < 18 * 60) return "Skrócona sesja CME"
        return null
    }

    /**
     * Ocenia status rynku rozdzielając rynek zamknięty od nieaktualnych danych.
     * Gdy harmonogram CME mówi, że rynek jest otwarty, nigdy nie zwraca "ZAMKNIĘTY".
     */
    fun evaluateStatus(now: Instant = Instant.now(), priceTime: Instant?): MarketStatus {
        val reason = closedReason(now)
        val ageMin = priceTime?.let {
            val diff = Duration.between(it, now).toMinutes()
            if (diff < 0) 0L else diff
        }
        if (reason != null) {
            // wersja 1.12: codzienna przerwa techniczna CME to "PRZERWA", a nie mylące "ZAMKNIĘTY"
            val badge = if (reason == "Przerwa dobowa CME") "PRZERWA" else "ZAMKNIĘTY"
            return MarketStatus(
                open = false,
                stale = false,
                badgeApp = badge,
                badgeWidget = badge,
                reasonPl = reason,
                priceAgeMinutes = ageMin,
            )
        }
        // Zaraz po otwarciu CME o 18:00 ET opóźniony kanał jeszcze przez kilka minut podaje
        // ostatnie notowanie sprzed przerwy. Nie oznaczaj tego od razu jako starych danych.
        val ny = now.atZone(NEW_YORK)
        val minutes = ny.hour * 60 + ny.minute
        val reopenGrace = minutes in (18 * 60) until (18 * 60 + 20) && priceTime != null && run {
            var probe = ny.withHour(18).withMinute(0).withSecond(0).withNano(0).minusMinutes(1)
            var grace = false
            for (i in 0 until 5 * 24 * 4) {
                if (isMarketOpen(probe.toInstant())) {
                    grace = !priceTime.isBefore(probe.toInstant().minusSeconds(PRICE_STALE_MINUTES * 60))
                    break
                }
                probe = probe.minusMinutes(15)
            }
            grace
        }
        val stale = ageMin == null || (ageMin > PRICE_STALE_MINUTES && !reopenGrace)
        return if (stale) {
            MarketStatus(
                open = true,
                stale = true,
                badgeApp = "STARE DANE",
                badgeWidget = "STARE DANE",
                reasonPl = "Rynek otwarty, brak świeżego notowania",
                priceAgeMinutes = ageMin,
            )
        } else {
            MarketStatus(
                open = true,
                stale = false,
                badgeApp = "NA ŻYWO",
                badgeWidget = "NA ŻYWO",
                reasonPl = "Rynek otwarty",
                priceAgeMinutes = ageMin,
            )
        }
    }

    fun formatShortPl(instant: Instant, now: Instant = Instant.now()): String {
        val d = instant.atZone(WARSAW)
        val n = now.atZone(WARSAW)
        return if (d.toLocalDate() == n.toLocalDate()) TIME_PL.format(d) else DATE_TIME_PL.format(d)
    }

    fun parseIsoInstant(iso: String?): Instant? {
        if (iso.isNullOrBlank()) return null
        return try {
            OffsetDateTime.parse(iso.trim()).toInstant()
        } catch (_: Exception) {
            try {
                Instant.parse(iso.trim())
            } catch (_: Exception) {
                null
            }
        }
    }

    fun formatPriceFreshnessPl(
        now: Instant,
        priceTime: Instant?,
        status: MarketStatus,
        directFetch: Boolean,
    ): String {
        if (priceTime == null) return "Cena: brak czasu notowania"
        val ts = formatShortPl(priceTime, now)
        val age = status.priceAgeMinutes ?: 0L
        return when {
            !status.open -> "Ostatnie notowanie: " + ts + " (" + status.reasonPl + ")"
            status.stale -> "Cena z " + ts + " (nieaktualna · " + age + " min temu)"
            directFetch && age >= 5 -> "Cena: " + ts + " (opóźn. ~" + age + " min · Yahoo)"
            directFetch -> "Cena: " + ts + " (bezpośrednio)"
            else -> "Cena: " + ts + " (z serwera)"
        }
    }

    fun formatNewsFreshnessPl(now: Instant, newsUpdatedAt: Instant?, marketOpen: Boolean): Pair<String, Boolean> {
        if (newsUpdatedAt == null) return "Newsy: brak" to marketOpen
        val ts = formatShortPl(newsUpdatedAt, now)
        val age = Duration.between(newsUpdatedAt, now).toMinutes().coerceAtLeast(0L)
        val stale = marketOpen && age > NEWS_STALE_MINUTES
        val label = if (stale) "Newsy: " + ts + " (opóźn. serwera " + age + " min)" else "Newsy: " + ts
        return label to stale
    }
}
