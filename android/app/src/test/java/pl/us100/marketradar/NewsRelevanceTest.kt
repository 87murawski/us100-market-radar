package pl.us100.marketradar

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NewsRelevanceTest {
    @Test
    fun dropsAdviceAndMinorCompanies() {
        assertFalse(NewsRelevance.isRelevant("Pfizer Fell 5% Over 3 Months: This Wall Street Pro Expects 27% Gains Moving Forward"))
        assertFalse(NewsRelevance.isRelevant("Should You Buy Every Stock That Joins the Nasdaq 100?"))
        assertFalse(NewsRelevance.isRelevant("5 Stock Picks Last Week From Wall Street's Most Accurate Analysts"))
        assertFalse(NewsRelevance.isRelevant("Local stocks plunge 2.4% on US tariffs"))
        assertFalse(NewsRelevance.isRelevant("Anthropic Shares Fall 4.2% in First Nasdaq-100 Session After Steeper Midday Drop"))
    }

    @Test
    fun keepsMarketMovingAndReservesFive() {
        val cuba = NewsRelevance.classify("Nasdaq 100 Futures Drop Nearly 1.5% After US Launches Military Strike on Cuba")
        assertTrue(cuba.keep)
        assertTrue(cuba.impact in 3..4)
        assertEquals("SPADKOWY", cuba.direction)
        val chips = NewsRelevance.classify("Chips Crash Pre-Market: Nvidia, AMD, Micron Slide Up To 5% As Trump Lets China Chip Curbs Become Law")
        assertTrue(chips.keep)
        assertEquals(5, NewsRelevance.classify("Fed cuts rates by 50 basis points in emergency meeting").impact)
    }

    @Test
    fun displayFilterRemovesCachedFillerAndFixesTranslation() {
        val items = listOf(
            NewsItem("live_1", "Pfizer spadł o 5% w ciągu 3 miesięcy", "", "RYNEK", 3, "WZROSTOWY", "KORZYSTNA", "13:27", "Telefon", "https://a", 1L,
                "Pfizer Fell 5% Over 3 Months: This Wall Street Pro Expects 27% Gains Moving Forward"),
            NewsItem("s1", "Singapurska prokuratura pobiera opłatę od Megaspeed w związku z chipami Nvidii", "", "RYNEK", 5, "SPADKOWY", "NIEKORZYSTNA", "07:18", "Google", "https://b", 2L,
                "Singapore prosecutors charge Megaspeed in case linked to Nvidia chips"),
            NewsItem("s2", "Kontrakty na Nasdaq 100 tracą ponad 1%", "", "WAŻNE", 5, "SPADKOWY", "NIEKORZYSTNA", "09:37", "Google", "https://c", 3L,
                "Nasdaq 100 Futures Drop Nearly 1.5% After US Launches Military Strike on Cuba"),
        )
        val out = NewsRelevance.filterForDisplay(items)
        assertEquals(listOf("s1", "s2"), out.map { it.id })
        assertTrue(out[0].titlePl.contains("zarzuty"))
        assertFalse(out[0].titlePl.contains("opłat"))
        assertTrue(out.all { it.impact in 3..4 })
    }

    @Test
    fun mergeAppliesFilter() {
        val server = listOf(
            NewsItem("p", "Czy powinieneś kupować wszystkie akcje", "", "RYNEK", 3, "NEUTRALNY", "NEUTRALNA", "13:22", "Google", "https://p", 1L,
                "Should You Buy Every Stock That Joins the Nasdaq 100?"),
        )
        assertTrue(RadarData.mergeNews(server, emptyList()).isEmpty())
    }

    @Test
    fun v19DeescalationPressConferenceAndMacroPrints() {
        val peace = NewsRelevance.classify("TRUMP: CUBANS TOLD RUBIO THEY WANT PEACE")
        assertTrue(peace.keep)
        assertEquals(4, peace.impact)
        assertEquals("WZROSTOWY", peace.direction)
        assertEquals("KORZYSTNA", sentimentLabel(null, peace.direction))
        val wire = NewsRelevance.classify("FinancialJuice: Trump: Cubans told Rubio they want peace - Fox News.")
        assertTrue(wire.keep)
        val press = NewsRelevance.classify("Trump: Press conference at Mar-A-Lago, on Cuba, at 09:30 ET")
        assertTrue(press.keep)
        assertTrue(press.impact in 3..4)
        assertEquals("NEUTRALNY", press.direction)
        assertTrue(NewsRelevance.isRelevant("US CPI MoM Actual 0.3% (Forecast 0.2%, Previous 0.2%)"))
        assertTrue(NewsRelevance.isRelevant("US Nonfarm Payrolls Actual 180K (Forecast 150K, Previous 120K)"))
        assertFalse(NewsRelevance.isRelevant("Germany CPI MoM Actual 0.2% (Forecast 0.1%, Previous 0.3%)"))
        assertFalse(NewsRelevance.isRelevant("Japan November retail sales rise 2.2% year/year: govt (Poll: +2.4%)"))
        assertFalse(NewsRelevance.isRelevant("SNB Interest Rate Probabilities"))
        assertFalse(NewsRelevance.isRelevant("US Treasury sells 10-year notes at auction, high yield 4.2%"))
        assertEquals("w sprawie Kuby", NewsTextTools.fixMarketTranslation(
            "Trump: Press conference at Mar-A-Lago, on Cuba, at 09:30 ET",
            "Trump: Konferencja prasowa w Mar-A-Lago na Kubie o godz. 09:30 ET").substringAfter("Mar-A-Lago ").substringBefore(" o godz"))
    }
}
