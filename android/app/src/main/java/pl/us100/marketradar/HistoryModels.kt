package pl.us100.marketradar

import org.json.JSONObject

data class HistoryItem(
    val id: String,
    val titlePl: String,
    val summaryPl: String,
    val category: String,
    val impact: Int,
    val direction: String,
    val sentimentPl: String,
    val datetimePl: String,
    val source: String,
    val url: String,
)

data class HistoryDay(
    val date: String,
    val datePl: String,
    val headlinePl: String,
    val items: List<HistoryItem>,
)

data class HistoryData(
    val updatedLabel: String,
    val days: List<HistoryDay>,
) {
    companion object {
        fun parse(json: String): HistoryData {
            val root = JSONObject(json)
            val daysArr = root.optJSONArray("days")
            val days = ArrayList<HistoryDay>()
            if (daysArr != null) {
                for (i in 0 until daysArr.length()) {
                    val d = daysArr.optJSONObject(i) ?: continue
                    val itemsArr = d.optJSONArray("items")
                    val items = ArrayList<HistoryItem>()
                    if (itemsArr != null) {
                        for (j in 0 until itemsArr.length()) {
                            val n = itemsArr.optJSONObject(j) ?: continue
                            items.add(
                                HistoryItem(
                                    id = n.optString("id"),
                                    titlePl = n.optString("title_pl", n.optString("title_original")),
                                    summaryPl = n.optString("summary_pl"),
                                    category = n.optString("category", "RYNEK"),
                                    impact = n.optInt("impact", 2),
                                    direction = n.optString("direction", "NEUTRALNY"),
                                    sentimentPl = sentimentLabel(n.optString("sentiment_pl"), n.optString("direction", "NEUTRALNY")),
                                    datetimePl = n.optString("datetime_pl", n.optString("time_pl")),
                                    source = n.optString("source"),
                                    url = n.optString("url"),
                                )
                            )
                        }
                    }
                    days.add(
                        HistoryDay(
                            date = d.optString("date"),
                            datePl = d.optString("date_pl", d.optString("date")),
                            headlinePl = d.optString("headline_pl"),
                            items = items,
                        )
                    )
                }
            }
            return HistoryData(root.optString("updated_label", ""), days)
        }
    }
}
