package pl.us100.marketradar

import android.content.Context
import androidx.glance.appwidget.updateAll
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.util.concurrent.TimeUnit

/** Odświeżanie w tle co 15 minut (minimum Androida) + odświeżanie na żądanie. */
class RadarRefreshWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        withContext(Dispatchers.IO) {
            RadarRepository.refresh(applicationContext)
            RadarRepository.refreshCalendar(applicationContext)
        }
        try {
            CalendarScheduler.reschedule(applicationContext)
        } catch (_: Exception) {
        }
        try {
            RadarWidgetUpdater.updateAll(applicationContext)
        } catch (e: Exception) {
            // widżet może nie być dodany - to nie jest błąd
        }
        return Result.success()
    }

    companion object {
        private const val PERIODIC = "radar_periodic_refresh"
        private const val ONE_TIME = "radar_refresh_now"

        fun schedulePeriodic(context: Context) {
            val constraints = Constraints.Builder()
                .setRequiredNetworkType(NetworkType.CONNECTED)
                .build()
            val request = PeriodicWorkRequestBuilder<RadarRefreshWorker>(15, TimeUnit.MINUTES)
                .setConstraints(constraints)
                .build()
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(
                PERIODIC, ExistingPeriodicWorkPolicy.KEEP, request
            )
        }

        fun refreshNow(context: Context) {
            val constraints = Constraints.Builder()
                .setRequiredNetworkType(NetworkType.CONNECTED)
                .build()
            val request = OneTimeWorkRequestBuilder<RadarRefreshWorker>()
                .setConstraints(constraints)
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork(
                ONE_TIME, ExistingWorkPolicy.REPLACE, request
            )
        }
    }
}
