package com.masjid.signage

import android.app.AlarmManager
import android.app.Application
import android.app.PendingIntent
import android.content.Intent
import coil.ImageLoader
import coil.ImageLoaderFactory
import coil.disk.DiskCache
import coil.memory.MemoryCache
import com.masjid.signage.data.CrashLog

/**
 * Saves any crash to a file (sent with the next sync, see [CrashLog]) and configures Coil
 * so flyer images are kept on disk and shown even with no internet.
 * Flyer file names contain a content hash, so cached copies never go stale.
 */
class MasjidApp :
    Application(),
    ImageLoaderFactory {
    override fun onCreate() {
        super.onCreate()
        val crashLog = CrashLog(filesDir)
        val previous = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { thread, throwable ->
            val restart = crashLog.shouldRestart()
            crashLog.record(throwable, BuildConfig.VERSION_NAME, thread.name)
            if (restart) scheduleRestart()
            previous?.uncaughtException(thread, throwable)
        }
    }

    /**
     * Reopens the signage screen a few seconds after a crash, so the TV does not sit on the
     * Google TV home screen until someone reboots it. Like [BootReceiver], this relies on the
     * "display over other apps" permission granted by install-on-tv.bat.
     */
    private fun scheduleRestart() {
        runCatching {
            val launch =
                Intent(this, MainActivity::class.java).addFlags(
                    Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP,
                )
            val pending =
                PendingIntent.getActivity(
                    this,
                    RESTART_REQUEST_CODE,
                    launch,
                    PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_CANCEL_CURRENT,
                )
            getSystemService(AlarmManager::class.java)
                ?.set(AlarmManager.RTC, System.currentTimeMillis() + RESTART_DELAY_MS, pending)
        }
    }

    private companion object {
        const val RESTART_REQUEST_CODE = 4021
        const val RESTART_DELAY_MS = 3_000L
    }

    override fun newImageLoader(): ImageLoader =
        ImageLoader
            .Builder(this)
            .memoryCache { MemoryCache.Builder(this).maxSizePercent(0.20).build() }
            .diskCache {
                DiskCache
                    .Builder()
                    .directory(filesDir.resolve("flyer_cache"))
                    .maxSizeBytes(300L * 1024 * 1024)
                    .build()
            }.respectCacheHeaders(false)
            .build()
}
