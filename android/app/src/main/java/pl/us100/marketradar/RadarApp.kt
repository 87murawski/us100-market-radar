package pl.us100.marketradar

import android.app.Application

class RadarApp : Application() {
    override fun onCreate() {
        super.onCreate()
        RadarRefreshWorker.schedulePeriodic(this)
    }
}
