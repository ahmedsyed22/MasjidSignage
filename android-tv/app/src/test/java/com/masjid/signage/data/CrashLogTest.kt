package com.masjid.signage.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.time.Instant

class CrashLogTest {
    @get:Rule val tmp = TemporaryFolder()

    private val crashTime = Instant.parse("2026-12-15T03:12:45.678Z")

    @Test
    fun nothingRecordedReadsNull() {
        assertNull(CrashLog(tmp.root).read())
    }

    @Test
    fun recordsTimeVersionAndStackTrace() {
        val log = CrashLog(tmp.root)
        log.record(IllegalStateException("boom"), "1.5.3", "main", crashTime)
        val report = log.read()!!
        assertEquals("2026-12-15T03:12:45Z", report.at)
        assertTrue(report.text.startsWith("App 1.5.3 · thread main\n"))
        assertTrue(report.text.contains("java.lang.IllegalStateException: boom"))
        assertTrue(report.text.contains("CrashLogTest"))
    }

    @Test
    fun longReportsAreCut() {
        val log = CrashLog(tmp.root)
        log.record(RuntimeException("x".repeat(20_000)), "1.5.3", "main", crashTime)
        assertTrue(log.read()!!.text.length <= CrashLog.MAX_CHARS)
    }

    @Test
    fun markSentStopsReportingButKeepsTheTime() {
        val log = CrashLog(tmp.root)
        log.record(RuntimeException("boom"), "1.5.3", "main", crashTime)
        log.markSent()
        assertNull(log.read())
        assertFalse(log.shouldRestart(crashTime.plusSeconds(30)))
    }

    @Test
    fun restartsAfterFirstCrashButNotInALoop() {
        val log = CrashLog(tmp.root)
        assertTrue(log.shouldRestart(crashTime))
        log.record(RuntimeException("boom"), "1.5.3", "main", crashTime)
        assertFalse(log.shouldRestart(crashTime.plusSeconds(10)))
        assertTrue(log.shouldRestart(crashTime.plusSeconds(CrashLog.RESTART_GAP_SECONDS + 1)))
    }

    @Test
    fun newCrashReplacesTheOldOne() {
        val log = CrashLog(tmp.root)
        log.record(RuntimeException("first"), "1.5.3", "main", crashTime)
        log.markSent()
        log.record(RuntimeException("second"), "1.5.3", "main", crashTime.plusSeconds(600))
        val report = log.read()!!
        assertEquals("2026-12-15T03:22:45Z", report.at)
        assertTrue(report.text.contains("second"))
    }
}
