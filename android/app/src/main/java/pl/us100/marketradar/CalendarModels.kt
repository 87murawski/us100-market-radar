package pl.us100.marketradar

import org.json.JSONObject

data class CalendarEvent(
    val id: String,
    val titlePl: String,
    val timeUtc: String,
    val timePl: String,
    val date: String,
    val hourPl: String,
    val datePl: String,
    val importance: String,
    val reminder: Boolean,
    val forecast: String,
    val previous: String,
)

data class CalendarData(
    val updatedLabel: String,
    val events: List<CalendarEvent>,
) {
    companion object {
        fun parse(json: String): CalendarData {
            val root = JSONObject(json)
            val arr = root.optJSONArray("events")
            val out = ArrayList<CalendarEvent>()
            if (arr != null) {
                for (i in 0 until arr.length()) {
                    val e = arr.optJSONObject(i) ?: continue
                    out.add(
                        CalendarEvent(
                            id = e.optString("id"),
                            titlePl = e.optString("title_pl"),
                            timeUtc = e.optString("time_utc"),
                            timePl = e.optString("time_pl"),
                            date = e.optString("date"),
                            hourPl = e.optString("hour_pl"),
                            datePl = e.optString("date_pl", e.optString("date")),
                            importance = e.optString("importance", "średnia"),
                            reminder = e.optBoolean("reminder", false),
                            forecast = e.optString("forecast"),
                            previous = e.optString("previous"),
                        )
                    )
                }
            }
            return CalendarData(root.optString("updated_label", ""), out)
        }
    }
}
