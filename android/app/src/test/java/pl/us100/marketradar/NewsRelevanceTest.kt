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
}
