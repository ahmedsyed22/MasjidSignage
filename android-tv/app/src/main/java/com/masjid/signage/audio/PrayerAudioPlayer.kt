package com.masjid.signage.audio

import android.content.Context
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.util.Log
import com.masjid.signage.R
import java.io.File

enum class PrayerSound(
    val rawRes: Int,
) {
    ADHAN_CHIME(R.raw.adhan_chime),
    ADHAN_FULL(R.raw.adhan_full),
    IQAMAH_CHIME(R.raw.iqamah_beep),
}

/**
 * Plays Adhan / Iqamah sounds over HDMI. Uses USAGE_ALARM so playback is not ducked or
 * blocked like media. A custom MP3 downloaded from the admin panel is used when present;
 * if it fails to play, the bundled res/raw sound is used instead.
 */
class PrayerAudioPlayer(
    private val context: Context,
) {
    private var player: MediaPlayer? = null

    fun play(
        sound: PrayerSound,
        volumePercent: Int,
        customFile: File? = null,
    ) {
        stop()
        val volume = volumePercent.coerceIn(0, 100) / 100f
        if (volume <= 0f) return
        val usingCustom = customFile != null && customFile.exists()
        val mp = MediaPlayer()
        try {
            mp.setAudioAttributes(
                AudioAttributes
                    .Builder()
                    .setUsage(AudioAttributes.USAGE_ALARM)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                    .build(),
            )
            if (usingCustom) {
                mp.setDataSource(customFile!!.absolutePath)
            } else {
                context.resources.openRawResourceFd(sound.rawRes).use { afd ->
                    mp.setDataSource(afd.fileDescriptor, afd.startOffset, afd.length)
                }
            }
            mp.setVolume(volume, volume)
            mp.setOnPreparedListener { it.start() }
            mp.setOnCompletionListener { release(it) }
            mp.setOnErrorListener { p, what, extra ->
                Log.w(TAG, "Playback error what=$what extra=$extra for $sound")
                release(p)
                if (usingCustom) play(sound, volumePercent, null)
                true
            }
            player = mp
            mp.prepareAsync()
        } catch (e: Exception) {
            Log.w(TAG, "Could not play $sound", e)
            release(mp)
            if (usingCustom) play(sound, volumePercent, null)
        }
    }

    fun stop() {
        player?.let { mp ->
            runCatching { if (mp.isPlaying) mp.stop() }
            mp.release()
        }
        player = null
    }

    private fun release(mp: MediaPlayer) {
        if (player === mp) player = null
        runCatching { mp.release() }
    }

    private companion object {
        const val TAG = "PrayerAudioPlayer"
    }
}
