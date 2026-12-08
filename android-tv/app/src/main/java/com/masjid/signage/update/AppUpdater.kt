package com.masjid.signage.update

import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.os.Build
import android.util.Log
import com.masjid.signage.BuildConfig
import com.masjid.signage.data.AppUpdate
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.security.MessageDigest
import java.time.ZonedDateTime
import java.util.concurrent.TimeUnit

/**
 * Keeps the TV app up to date without anyone touching the box.
 *
 * Each sync tells the TV the newest version on the server. If it is newer than this build,
 * the TV waits for the quiet window (1:00-3:00 AM, well clear of Isha and Fajr), downloads
 * the APK, checks its SHA-256 and installs it with PackageInstaller. On Android 12+ an app
 * may update itself with no prompt; afterwards BootReceiver (MY_PACKAGE_REPLACED) reopens
 * the screen. Older Android would need a click on the TV, so there the install is left for
 * the "Install update" item in the TV menu instead of putting a dialog over the prayer times.
 *
 * Needs the "install unknown apps" permission, granted once per box with:
 *   adb shell appops set com.masjid.signage REQUEST_INSTALL_PACKAGES allow
 */
class AppUpdater(
    private val context: Context,
) {
    private val prefs = context.getSharedPreferences("app_updater", Context.MODE_PRIVATE)
    private val client =
        OkHttpClient
            .Builder()
            .connectTimeout(30, TimeUnit.SECONDS)
            .readTimeout(60, TimeUnit.SECONDS)
            .callTimeout(10, TimeUnit.MINUTES)
            .build()

    /** Short status for the TV menu, e.g. "Up to date" or "v1.3.0 installs tonight". */
    fun status(update: AppUpdate?): String =
        when {
            update == null || update.versionCode <= BuildConfig.VERSION_CODE -> "Up to date"
            !canInstall() -> "v${update.versionName} available, but install permission is off"
            !silentInstallSupported() -> "v${update.versionName} available: choose Install update"
            else ->
                prefs.getString(KEY_LAST_ERROR, null)?.let { "Update failed: $it" }
                    ?: "v${update.versionName} installs tonight (1-3 AM)"
        }

    fun isNewer(update: AppUpdate?): Boolean = update != null && update.versionCode > BuildConfig.VERSION_CODE

    /** Called after every successful sync. Installs only inside the night window, at most every 2 hours. */
    suspend fun maybeUpdateOvernight(
        update: AppUpdate?,
        now: ZonedDateTime = ZonedDateTime.now(),
    ) {
        if (!isNewer(update) || update == null) return
        if (now.hour !in WINDOW_START_HOUR until WINDOW_END_HOUR) return
        if (!silentInstallSupported() || !canInstall()) return
        val last = prefs.getLong(KEY_LAST_ATTEMPT, 0L)
        if (System.currentTimeMillis() - last < RETRY_GAP_MS) return
        install(update)
    }

    /** Download, verify and install now. Used overnight and by "Install update" in the TV menu. */
    suspend fun install(update: AppUpdate): Boolean {
        prefs.edit().putLong(KEY_LAST_ATTEMPT, System.currentTimeMillis()).apply()
        return try {
            val apk = download(update)
            commit(apk)
            prefs.edit().remove(KEY_LAST_ERROR).apply()
            true
        } catch (e: Exception) {
            Log.w(TAG, "Update to ${update.versionName} failed", e)
            prefs.edit().putString(KEY_LAST_ERROR, e.message?.take(80) ?: e.javaClass.simpleName).apply()
            false
        }
    }

    fun canInstall(): Boolean = Build.VERSION.SDK_INT < Build.VERSION_CODES.O || context.packageManager.canRequestPackageInstalls()

    private fun silentInstallSupported(): Boolean = Build.VERSION.SDK_INT >= Build.VERSION_CODES.S

    private suspend fun download(update: AppUpdate): File =
        withContext(Dispatchers.IO) {
            require(update.url.startsWith("https://")) { "Update link must be https" }
            val target = File(context.cacheDir, "update.apk")
            val request = Request.Builder().url(update.url).build()
            client.newCall(request).execute().use { response ->
                check(response.isSuccessful) { "Download failed (HTTP ${response.code})" }
                val body = checkNotNull(response.body) { "Empty download" }
                val digest = MessageDigest.getInstance("SHA-256")
                target.outputStream().use { out ->
                    body.byteStream().use { input ->
                        val buf = ByteArray(64 * 1024)
                        while (true) {
                            val n = input.read(buf)
                            if (n < 0) break
                            digest.update(buf, 0, n)
                            out.write(buf, 0, n)
                        }
                    }
                }
                val hex = digest.digest().joinToString("") { "%02x".format(it) }
                if (update.sha256.isNotBlank() && !hex.equals(update.sha256, ignoreCase = true)) {
                    target.delete()
                    error("Downloaded file is damaged (checksum mismatch)")
                }
            }
            target
        }

    private suspend fun commit(apk: File) =
        withContext(Dispatchers.IO) {
            val installer = context.packageManager.packageInstaller
            val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
            params.setAppPackageName(context.packageName)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
            }
            val sessionId = installer.createSession(params)
            installer.openSession(sessionId).use { session ->
                session.openWrite("base.apk", 0, apk.length()).use { out ->
                    apk.inputStream().use { it.copyTo(out) }
                    session.fsync(out)
                }
                val intent = Intent(context, UpdateStatusReceiver::class.java)
                val flags =
                    PendingIntent.FLAG_UPDATE_CURRENT or
                        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) PendingIntent.FLAG_MUTABLE else 0
                val pending = PendingIntent.getBroadcast(context, sessionId, intent, flags)
                // The process is replaced once this commits; BootReceiver reopens the screen.
                session.commit(pending.intentSender)
            }
        }

    companion object {
        private const val TAG = "AppUpdater"
        const val WINDOW_START_HOUR = 1
        const val WINDOW_END_HOUR = 3
        private const val RETRY_GAP_MS = 2 * 60 * 60 * 1000L
        private const val KEY_LAST_ATTEMPT = "last_attempt"
        internal const val KEY_LAST_ERROR = "last_error"
    }
}
