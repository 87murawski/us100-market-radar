package pl.us100.marketradar

import org.json.JSONObject

fun sentimentLabel(sentiment: String?, direction: String?): String {
    val s = (sentiment ?: "").uppercase().trim()
    if (s == "KORZYSTNA" || s == "NIEKORZYSTNA" || s == "NEUTRALNA") return s
    return when ((direction ?: "").uppercase().trim()) {
        "WZROSTOWY" -> "KORZYSTNA"
        "SPADKOWY" -> "NIEKORZYSTNA"
        else -> "NEUTRALNA"
    }
}

fun sentimentText(label: String): String = when (label) {
    "KORZYSTNA" -> "▲ korzystna dla US100"
    "NIEKORZYSTNA" -> "▼ niekorzystna dla US100"
    else -> "● neutralna dla US100"
}

data class NewsItem(
    val id: String,
    val titlePl: String,
    val summaryPl: String,
    val category: String,
    val impact: Int,
    val direction: String,
    val sentimentPl: String,
    val timePl: String,
    val source: String,
    val url: String,
)

data class RadarData(
    val updatedLabel: String,
    val updatedTimePl: String,
    val priceLabel: String,
    val pricePl: String,
    val changePl: String,
    val changePct: Double,
    val marketOpen: Boolean,
    val status: String,
    val trendStatus: String,
    val trendBasis: String,
    val trendDetail: String,
    val news: List<NewsItem>,
    val analysisPl: String,
    val aiSource: String,
) {
    companion object {
        fun parse(json: String): RadarData {
            val root = JSONObject(json)
            val m = root.optJSONObject("market") ?: JSONObject()
            val t = root.optJSONObject("trend") ?: JSONObject()
            val a = root.optJSONObject("analysis") ?: JSONObject()
            val meta = root.optJSONObject("meta") ?: JSONObject()
            val arr = root.optJSONArray("news")
            val news = ArrayList<NewsItem>()
            if (arr != null) {
                for (i in 0 until arr.length()) {
                    val n = arr.optJSONObject(i) ?: continue
                    news.add(
                        NewsItem(
                            id = n.optString("id"),
                            titlePl = n.optString("title_pl", n.optString("title_original")),
                            summaryPl = n.optString("summary_pl"),
                            category = n.optString("category", "RYNEK"),
                            impact = n.optInt("impact", 2),
                            direction = n.optString("direction", "NEUTRALNY"),
                            sentimentPl = sentimentLabel(n.optString("sentiment_pl"), n.optString("direction", "NEUTRALNY")),
                            timePl = n.optString("time_pl"),
                            source = n.optString("source"),
                            url = n.optString("url"),
                        )
                    )
                }
            }
            val open = m.optBoolean("market_open", false)
            return RadarData(
                updatedLabel = root.optString("updated_label", ""),
                updatedTimePl = root.optString("updated_time_pl", ""),
                priceLabel = m.optString("label", "US100 (NQ=F · nie XTB)"),
                pricePl = m.optString("price_pl", "—"),
                changePl = m.optString("change_pl", ""),
                changePct = m.optDouble("change_pct", 0.0),
                marketOpen = open,
                status = m.optString("status", if (open) "NA ŻYWO" else "ZAMKNIĘTY"),
                trendStatus = t.optString("status", "KONSOLIDACJA"),
                trendBasis = t.optString("basis", "15m · EMA20/50 + RSI"),
                trendDetail = t.optString("detail", ""),
                news = news,
                analysisPl = a.optString("text_pl", ""),
                aiSource = meta.optString("ai", ""),
            )
        }
    }
}
