package pl.us100.marketradar

import org.junit.Assert.*
import org.junit.Test
import java.time.Instant

class Version117NewsTest {
    private val h1 = "Fed sygnalizuje dalsze podwyżki stóp procentowych w USA, aby utrzymać inflację pod kontrolą"
    private val h2 = "Fed sygnalizuje potencjalne podwyżki stóp procentowych w związku z utrzymującymi się obawami o inflację"
    private fun time(s: String): Long = java.time.OffsetDateTime.parse("2026-12-30T" + s + ":00+01:00").toInstant().toEpochMilli()

    private fun item(id: String, title: String, at: String, phone: Boolean = true,
                     original: String? = null, source: String = if (phone) "Telefon · Google News Fed / Example" else "FinancialJuice",
                     late: Boolean? = true) =
        NewsItem(
            id = id, titlePl = title, summaryPl = "Opis serwera", category = "MAKRO", impact = 3,
            direction = "WZROSTOWY", sentimentPl = "KORZYSTNA", timePl = at, source = source,
            url = "https://example.com/" + id, publishedAtMs = time(at),
            titleOriginal = original ?: if (phone) title else null, arrivedLate = if (phone) late else null,
        )

    private data class Case(val original: String, val polish: String, val direction: String,
                            val impact: Int, val google: Int, val googleLate: Int)

    // 20 rzeczywistych nagłówków z 30.12.2026 i wyniki backendu.
    private val today = listOf(
        Case("Wall Street ends lower on SpaceX and hawkish Fed minutes, Santa rally under threat", "Wall Street kończy sesję niżej przez SpaceX i jastrzębie protokoły Fed", "SPADKOWY", 2, 1, 1),
        Case("Wall Street ends lower after FOMC minutes land (DJI)", "Wall Street kończy się spadkiem po wygłoszeniu protokołu FOMC (DJI)", "SPADKOWY", 2, 1, 1),
        Case("Short-term Treasury yields inch lower as investors assess Fed minutes", "Rentowności krótkoterminowych obligacji skarbowych spadają, gdy inwestorzy analizują protokół z posiedzenia Fed", "NEUTRALNY", 3, 2, 1),
        Case("Fed December meeting minutes show strong lean to more rate hikes, heightened inflation concern", "Protokoły Fed z grudniowego posiedzenia pokazują silną skłonność do podwyżek stóp", "SPADKOWY", 3, 2, 1),
        Case("Fed Officials See More Rate Hikes As Inflation Progress Stalls", "Urzędnicy Fed widzą więcej podwyżek stóp procentowych, ponieważ postępy w walce z inflacją wyhamowały", "SPADKOWY", 4, 3, 2),
        Case("Fed Minutes: Most participants assessed progress toward the 2% inflation goal had stalled", "Protokoły Fed: postępy w walce z inflacją utknęły w martwym punkcie", "NEUTRALNY", 3, 2, 1),
        Case("Hackers unsuccessfully tried to compromise Anthropic at the same time as Google's breach - Source ${'$'}GOOGL ${'$'}ANT", "Hakerzy bezskutecznie próbowali skompromitować Anthropic", "NEUTRALNY", 4, 3, 2),
        Case("Cybersecurity Stocks Rise After Alphabet Discloses Google Gemini Breach", "Spółki cyberbezpieczeństwa rosną po ujawnieniu przez Alphabet naruszenia Google Gemini", "WZROSTOWY", 2, 1, 1),
        Case("Fed officials backed December rate hike, signaled support for future increases after inflation ‘stalled,’ minutes show", "Z protokołu wynika, że urzędnicy Fed poparli grudniową podwyżkę stóp procentowych i zasygnalizowali poparcie dla przyszłych podwyżek po „zatrzymaniu się” inflacji.", "SPADKOWY", 4, 3, 2),
        Case("EIA: US distillate stocks hit 10-mth high, PADD3 nears pre-war levels", "EIA: Zapasy olejów opałowych w USA osiągnęły najwyższy poziom od 10 miesięcy, PADD3 zbliża się do poziomów sprzed wojny", "NEUTRALNY", 1, 1, 1),
        Case("AI Stocks Rally at US Market Open; Cybersecurity Names Lead Gains as CrowdStrike Jumps 3.67%", "Akcje AI rosły na otwarciu sesji w USA; na czele wzrostów sektor cyberbezpieczeństwa, CrowdStrike +3,67%", "WZROSTOWY", 3, 2, 1),
        Case("Kremlin: Russia's aim is not a short-term ceasefire, but a comprehensive settlement.", "Kreml: Celem Rosji nie jest krótkoterminowe zawieszenie broni, ale kompleksowe rozwiązanie konfliktu.", "NEUTRALNY", 3, 2, 1),
        Case("S&P 500 and Nasdaq-100: Futures Rise on Opening as Traders Await Fed Minutes", "S&P 500 i Nasdaq-100: Kontrakty rosną na otwarciu w oczekiwaniu na protokół Fed", "WZROSTOWY", 2, 1, 1),
        Case("US Chicago PMI Actual 53.9 (Forecast 56, Previous 57.4)", "Wskaźnik PMI dla przemysłu w Chicago wyniósł 53,9 pkt", "SPADKOWY", 2, 1, 1),
        Case("Wall Street opens little changed after two-day slide, with focus on Fed minutes", "Otwarcie Wall Street niewiele się zmieniło po dwudniowym spadku, ze szczególnym uwzględnieniem minut Fed", "NEUTRALNY", 2, 1, 1),
        Case("SNAPSHOT S&P 500, Nasdaq open higher as AI stocks recover before Fed minutes", "S&P 500 i Nasdaq rosną na otwarciu dzięki odbiciu spółek AI przed publikacją protokołu Fed", "WZROSTOWY", 2, 1, 1),
        Case("US Inflation Stays Hot: Why the Federal Reserve May Keep Interest Rates Higher for Longer", "Inflacja w USA pozostajena wysokim poziomie: dlaczego Fed może utrzymać stopy dłużej", "SPADKOWY", 3, 2, 1),
        Case("Stock Market Today: S&P 500, Nasdaq Futures Rise After Two Days of Losses as Traders Await Fed Meeting Minutes", "Kontrakty terminowe rosną przed publikacją protokołu z posiedzenia Fed", "WZROSTOWY", 2, 1, 1),
        Case("Treasury yields edge higher ahead of Fed minutes, as traders weigh a January hike", "Rentowności obligacji rosną przed protokołem Fed, a traderzy rozważają podwyżkę w styczniu", "SPADKOWY", 2, 1, 1),
        Case("U.S. stock futures tick higher ahead of Fed minutes", "Kontrakty terminowe na akcje w USA rosną przed publikacją protokołu Fed", "WZROSTOWY", 2, 1, 1),
    )

    @Test fun screenshotHeadlinesAreUnfavorable() {
        for (h in listOf(h1, h2)) {
            assertEquals(h, "SPADKOWY", DirectNewsClient.score(h).direction)
            val cached = item("live_cached", h, "21:00")
            val shown = NewsRelevance.filterForDisplay(listOf(cached))
            assertEquals(1, shown.size)
            assertEquals("NIEKORZYSTNA", shown[0].sentimentPl)
            assertEquals(1, shown[0].impact)
        }
        assertEquals("SPADKOWY", DirectNewsClient.score("Fed signals further interest rate hikes in the US to keep inflation under control").direction)
        assertEquals("SPADKOWY", DirectNewsClient.score("Fed signals potential interest rate hikes amid persistent inflation concerns").direction)
    }

    @Test fun twentyRealHeadlinesMatchBackend() {
        assertEquals(20, today.size)
        for (c in today) {
            assertEquals(c.original, c.direction, SharedNewsScore.direction(c.original))
            assertEquals(c.original, c.impact, SharedNewsScore.baseImpact(c.original))
            assertEquals(c.original, c.google,
                SharedNewsScore.impact(c.original, "Telefon · Google News Fed / Example", "", false))
            assertEquals(c.original, c.googleLate,
                SharedNewsScore.impact(c.original, "Telefon · Google News Fed / Example", "", true))
        }
    }

    @Test fun macroAndNegationAreContextual() {
        val cases = mapOf(
            "US Treasury yields rise to highest level in months" to "SPADKOWY",
            "Hawkish Fed officials speak to investors" to "SPADKOWY",
            "US inflation concerns grow among investors" to "SPADKOWY",
            "Fed cuts interest rates by 25 basis points" to "WZROSTOWY",
            "Dovish Fed officials signal easier policy" to "WZROSTOWY",
            "Fed sygnalizuje obniżki stóp procentowych" to "WZROSTOWY",
            "US inflation cooled in December" to "WZROSTOWY",
            "Fed rules out further rate hikes" to "NEUTRALNY",
            "Fed delays rate cuts as officials meet" to "SPADKOWY",
            "Fed does not expect rate hikes" to "NEUTRALNY",
            "Fed publishes calendar for its meetings" to "NEUTRALNY",
            "Fed split between rate hikes and rate cuts" to "NEUTRALNY",
        )
        for ((h, expected) in cases) assertEquals(h, expected, SharedNewsScore.direction(h))
    }

    @Test fun fedMinutesMergeWithPhoneRehashesAndKeepFirstSource() {
        val server = item("s1", "Protokoły Fed z grudniowego posiedzenia pokazują silną skłonność do podwyżek stóp",
            "20:00", false, "Fed December meeting minutes show strong lean to more rate hikes, heightened inflation concern")
            .copy(direction = "SPADKOWY", sentimentPl = "NIEKORZYSTNA", serverVerified = true)
        val p1 = item("live_1", h1, "21:00")
        val p2 = item("live_2", h2, "20:56")
        val merged = RadarData.mergeNews(listOf(server), listOf(p1, p2))
        assertEquals(listOf("s1"), merged.map { it.id })
        assertEquals(listOf("live_2"), RadarData.mergeNews(emptyList(), listOf(p1, p2)).map { it.id })

        val earlier = item("live_early", h1, "19:58", source = "Telefon · CNBC Top News")
        val first = RadarData.mergeNews(listOf(server), listOf(earlier))
        assertEquals(1, first.size)
        assertEquals(earlier.source, first[0].source)
        assertEquals("NIEKORZYSTNA", first[0].sentimentPl)

        val nextDay = p1.copy(publishedAtMs = p1.publishedAtMs!! + 9L * 3600_000L)
        assertFalse(NewsTopics.sameTopic(server, nextDay))
        val nvidia = item("live_nv", "Nvidia pobiła oczekiwania", "21:05",
            original = "Nvidia earnings beat estimates and company raises guidance", source = "Telefon · Google News Big Tech / Example")
        assertEquals(setOf("s1", "live_nv"), RadarData.mergeNews(listOf(server), listOf(p1, nvidia)).map { it.id }.toSet())
    }

    @Test fun freshServerHidesPhoneAggregatorItemsButStaleServerAllowsUniqueFallback() {
        val now = Instant.parse("2026-12-30T21:43:00Z")
        assertTrue(RadarData.serverFresh("2026-12-30T22:30:00+01:00", now))
        assertFalse(RadarData.serverFresh("2026-12-30T22:28:00+01:00", now))
        assertFalse(RadarData.serverFresh("", now))
        val agg = item("live_agg", h1, "21:00")
        val direct = item("live_direct", "Nvidia pobiła oczekiwania", "21:05",
            original = "Nvidia earnings beat estimates and company raises guidance", source = "Telefon · CNBC Top News")
        assertEquals(listOf("live_direct"), RadarData.mergeNews(emptyList(), listOf(agg, direct), true).map { it.id })
        assertEquals(setOf("live_agg", "live_direct"), RadarData.mergeNews(emptyList(), listOf(agg, direct), false).map { it.id }.toSet())
    }

    @Test fun cachedPhoneItemsPreserveInitialDelayAndRescore() {
        val n = item("live_1", h1, "21:00", late = false)
        val restored = DirectNewsClient.fromJson(DirectNewsClient.toJson(listOf(n)))
        assertEquals(false, restored[0].arrivedLate)
        assertEquals(2, NewsRelevance.filterForDisplay(restored)[0].impact)
        assertEquals(3, SharedNewsScore.impact(
            "Trump announces new tariffs on China", "Telefon · Google News / Reuters", "https://news.google.com/rss/x", false).coerceAtMost(3))
        assertEquals(5, SharedNewsScore.impact(
            "Trump announces new tariffs on China", "Telefon · Google News / Reuters", "https://news.google.com/rss/x", false))
        assertEquals(3, SharedNewsScore.impact(
            "Trump announces new tariffs on China", "Telefon · Google News / Example", "", false))
    }
}
