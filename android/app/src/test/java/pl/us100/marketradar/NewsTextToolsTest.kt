package pl.us100.marketradar

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NewsTextToolsTest {
    private val cuba = listOf(
        "Nasdaq 100 Futures Drop Nearly 1.5% After US Launches Military Strike on Cuba",
        "Stock Market Today, Dec. 28: Markets Weigh Cuba Strike and Trump’s Chip Bill Reversal as Final Trading Week Begins",
        "US Markets today: Nasdaq Futures down 1%; Nvidia, Anthropic, Micron fall up to 4%; can Cuba tensions spoil Santa Rally?",
        "Stock Market Today: Dow Jones, S&P 500 Futures Fall After Trump Announces US Strike on Cuba— SMCI, RKLB",
        "US stock futures fall as China chip curbs and Cuba strikes unsettle investors",
        "Airline, cruise stocks fall premarket after U.S. attacks Cuba",
        "U.S. Stock Futures Fall After Trump Says U.S. Struck Cuba",
        "US stocks fall as traders weigh Cuba strike",
        "Stock futures fall after U.S. strikes Cuba (SPX)",
        "Hong Kong stocks deepen losses as US strike on Cuba compounds AI chip-curb jitters",
        "Trump Announces Precision U.S. Military Strike on Cuba; Taiwan Index Futures Night Session Turns Negative",
    )

    private fun item(id: String, original: String, titlePl: String, impact: Int, at: Long, source: String) =
        NewsItem(id, titlePl, "", "WAŻNE", impact, "SPADKOWY", "NIEKORZYSTNA", "", source, "https://x/" + id, at, original)

    @Test
    fun militaryStrikeIsDetectedButLaborStrikeIsNot() {
        assertTrue(NewsTextTools.isMilitaryStrike("US stocks fall as traders weigh Cuba strike"))
        assertTrue(NewsTextTools.isMilitaryStrike("Trump announces US strike on Cuba"))
        assertTrue(NewsTextTools.isMilitaryStrike("U.S. struck Cuba overnight"))
        assertTrue(NewsTextTools.isMilitaryStrike("Israel launches airstrikes on Gaza"))
        assertFalse(NewsTextTools.isMilitaryStrike("Boeing workers go on strike over pay"))
        assertFalse(NewsTextTools.isMilitaryStrike("Port workers strike on US East Coast threatens supply chains"))
        assertFalse(NewsTextTools.isMilitaryStrike("Option strike price rises"))
        assertEquals("Boeing workers go on strike over pay", NewsTextTools.prepareForTranslation("Boeing workers go on strike over pay"))
        assertTrue(NewsTextTools.prepareForTranslation("Trump announces US strike on Cuba").contains("US attack on Cuba"))
    }

    @Test
    fun polishStrajkIsFixedForMilitaryStrikeOnly() {
        assertEquals(
            "Giełdy w USA spadają, gdy inwestorzy rozważają atak na Kubie",
            NewsTextTools.fixPolishStrike("US stocks fall as traders weigh Cuba strike", "Giełdy w USA spadają, gdy inwestorzy rozważają strajk na Kubie")
        )
        assertEquals(
            "Pracownicy Boeinga rozpoczynają strajk",
            NewsTextTools.fixPolishStrike("Boeing workers go on strike over pay", "Pracownicy Boeinga rozpoczynają strajk")
        )
    }

    @Test
    fun cubaHeadlinesCollapseToServerRepresentative() {
        val base = 1_798_450_000_000L
        val server = item("srv", cuba[0], "Kontrakty na Nasdaq 100 tracą prawie 1,5% po amerykańskim uderzeniu militarnym na Kubę", 5, base, "Google News")
        val phone = cuba.drop(1).mapIndexed { i, t -> item("live_" + i, t, t, 5, base + (i + 1) * 600_000L, "Telefon · Google News") }
        val chips = item("chip", "Chips Crash Pre-Market: Nvidia, AMD, Micron Slide Up To 5% As Trump Lets China Chip Curbs Become Law", "Wyprzedaż chipów", 5, base, "Google News")
        val uni = item("uni", "EXCLUSIVE: Chinese military university seeks Nvidia chips despite US export curbs", "Chiński uniwersytet", 4, base, "Google News")
        val bill = item("bill", "Trump Rips Chip Bill, Veers From Taiwan Policy", "Trump", 4, base, "Google News")
        val merged = RadarData.mergeNews(listOf(server, chips, uni, bill), phone)
        val ids = merged.map { it.id }
        assertTrue(ids.contains("srv"))
        assertTrue(phone.none { it.id in ids })
        // wersja 1.8: nagłówki o tej samej sprawie (chipy/ustawa eksportowa) są łączone w jeden
        assertEquals(1, listOf("chip", "uni", "bill").count { it in ids })
        assertEquals(2, merged.size)
    }

    @Test
    fun differentEventsAreNotMerged() {
        assertFalse(NewsTextTools.sameEvent("US strikes Cuba", "Israel strikes Gaza"))
        assertFalse(NewsTextTools.sameEvent("US strikes Cuba", "Asian Stocks Fall as U.S. Chip-Export Curbs Loom"))
        assertTrue(NewsTextTools.sameEvent("US stocks fall as traders weigh Cuba strike", "Airline, cruise stocks fall premarket after U.S. attacks Cuba"))
    }

    @Test
    fun pluralStrajkiWithCubaBecomesAtaki() {
        assertEquals(
            "Ograniczenia eksportu chipów i ataki w sprawie Kuby",
            NewsTextTools.fixPolishStrike("", "Ograniczenia eksportu chipów i strajki w sprawie Kuby"),
        )
        assertEquals(
            "Ograniczenia eksportu chipów i ataki w sprawie Kuby",
            NewsTextTools.fixPolishStrike(
                "US stock futures fall as China chip curbs and Cuba strikes unsettle investors",
                "Ograniczenia eksportu chipów i strajki w sprawie Kuby",
            ),
        )
    }
}
