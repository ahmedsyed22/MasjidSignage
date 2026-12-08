package com.masjid.signage

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log

/**
 * Brings the signage app back after a power cut or an app update.
 *
 * Android 10+ blocks activity starts from the background unless the app holds the
 * "display over other apps" permission. Grant it once per Onn box with:
 *   adb shell appops set com.masjid.signage SYSTEM_ALERT_WINDOW allow
 */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(
        context: Context,
        intent: Intent,
    ) {
        when (intent.action) {
            Intent.ACTION_BOOT_COMPLETED,
            ACTION_QUICKBOOT_POWERON,
            Intent.ACTION_MY_PACKAGE_REPLACED,
            -> {
                val launch =
                    Intent(context, MainActivity::class.java).addFlags(
                        Intent.FLAG_ACTIVITY_NEW_TASK or
                            Intent.FLAG_ACTIVITY_CLEAR_TOP or
                            Intent.FLAG_ACTIVITY_SINGLE_TOP,
                    )
                try {
                    context.startActivity(launch)
                } catch (e: Exception) {
                    Log.w(TAG, "Could not open the signage screen after boot", e)
                }
            }
        }
    }

    private companion object {
        const val TAG = "BootReceiver"
        const val ACTION_QUICKBOOT_POWERON = "android.intent.action.QUICKBOOT_POWERON"
    }
}
