package com.masjid.signage.data

import java.io.File
import java.io.PrintWriter
import java.io.StringWriter
import java.time.Instant
import java.time.temporal.ChronoUnit

/** The last crash, as sent to the server with the next sync. */
data class CrashReport(
    /** UTC time of the crash, ISO 8601 (e.g. 2026-12-15T03:12:45Z). */
    val at: String,
    val text: String,
)

/**
 * Keeps the most recent crash in a small file so the TV can report it after it restarts.
 * Plain java.io only, so it works inside an uncaught-exception handler and in unit tests.
 */
class CrashLog(
    dir: File,
) {
    private val file = File(dir, FILE_NAME)
    private val sentFile = File(dir, SENT_FILE_NAME)

    fun record(
        throwable: Throwable,
        appVersion: String,
        threadName: String,
        now: Instant = Instant.now(),
    ) {
        runCatching {
            val trace = StringWriter().also { throwable.printStackTrace(PrintWriter(it)) }.toString()
            val text = "App $appVersion · thread $threadName\n$trace".take(MAX_CHARS)
            file.writeText("${now.truncatedTo(ChronoUnit.SECONDS)}\n$text")
        }
    }

    /** The crash not yet sent to the server, or null. */
    fun read(): CrashReport? = readFrom(file)

    private fun readFrom(source: File): CrashReport? =
        runCatching {
            if (!source.exists()) return null
            val content = source.readText()
            val at = content.substringBefore('\n').trim()
            val text = content.substringAfter('\n', "")
            if (at.isEmpty() || text.isBlank()) null else CrashReport(at, text)
        }.getOrNull()

    /**
     * True when the app should reopen itself after this crash: not when the previous crash
     * was under [RESTART_GAP_SECONDS] ago, so a crash that repeats at start-up cannot loop.
     */
    fun shouldRestart(now: Instant = Instant.now()): Boolean {
        val previous =
            listOf(file, sentFile)
                .mapNotNull { f -> readFrom(f)?.at?.let { runCatching { Instant.parse(it) }.getOrNull() } }
                .maxOrNull() ?: return true
        return previous.plusSeconds(RESTART_GAP_SECONDS).isBefore(now)
    }

    /** Called once the server has the report. Its time is kept for [shouldRestart]. */
    fun markSent() {
        if (!file.exists()) return
        sentFile.delete()
        if (!file.renameTo(sentFile)) file.delete()
    }

    companion object {
        const val FILE_NAME = "last_crash.txt"
        const val SENT_FILE_NAME = "last_crash_sent.txt"

        /** Enough for the exception and the top of the stack; keeps the sync request small. */
        const val MAX_CHARS = 6000

        const val RESTART_GAP_SECONDS = 120L
    }
}
