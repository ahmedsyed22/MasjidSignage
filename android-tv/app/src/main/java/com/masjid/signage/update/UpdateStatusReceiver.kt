package com.masjid.signage.update

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.os.Build
import android.util.Log

/** Result of an update install. Opens Android's confirm screen only when one is unavoidable. */
class UpdateStatusReceiver : BroadcastReceiver() {
    override fun onReceive(
        context: Context,
        intent: Intent,
    ) {
        val status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)
        val message = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE)
        when (status) {
            PackageInstaller.STATUS_SUCCESS -> Log.i(TAG, "Update installed")
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                // Only reached from "Install update" in the TV menu (someone is holding the remote)
                // or on boxes that refuse silent self-updates.
                val confirm =
                    if (Build.VERSION.SDK_INT >= 33) {
                        intent.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java)
                    } else {
                        @Suppress("DEPRECATION")
                        intent.getParcelableExtra(Intent.EXTRA_INTENT)
                    }
                confirm?.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                runCatching { if (confirm != null) context.startActivity(confirm) }
            }
            else -> {
                Log.w(TAG, "Update failed: $status $message")
                context
                    .getSharedPreferences("app_updater", Context.MODE_PRIVATE)
                    .edit()
                    .putString(AppUpdater.KEY_LAST_ERROR, message?.take(80) ?: "install error $status")
                    .apply()
            }
        }
    }

    private companion object {
        const val TAG = "UpdateStatus"
    }
}
