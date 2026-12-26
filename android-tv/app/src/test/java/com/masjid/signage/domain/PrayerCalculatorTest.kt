package com.masjid.signage.domain

import com.masjid.signage.data.DaySchedule
import com.masjid.signage.data.Flyer
import com.masjid.signage.data.IqamahChange
import com.masjid.signage.data.JumuahShift
import com.masjid.signage.data.MasjidInfo
import com.masjid.signage.data.PrayerTime
import com.masjid.signage.data.RamadanDay
import com.masjid.signage.data.RamadanInfo
import com.masjid.signage.data.ScreenConfig
import com.masjid.signage.data.SyncPayload
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Duration
import java.time.LocalDate
import java.time.ZoneId
import java.time.ZonedDateTime

class PrayerCalculatorTest {
    private val zone = ZoneId.of("America/New_York")

    private fun day(
        date: String,
        friday: Boolean = false,
    ) = DaySchedule(
        date = date,
        weekday = "",
        isFriday = friday,
        prayers =
            listOf(
                PrayerTime("fajr", "Fajr", "05:50", "06:15"),
                PrayerTime("sunrise", "Sunrise", "07:10", null),
                PrayerTime("dhuhr", "Dhuhr", "11:55", "13:30"),
                PrayerTime("asr", "Asr", "14:20", "14:45"),
                PrayerTime("maghrib", "Maghrib", "16:25", "16:30"),
                PrayerTime("isha", "Isha", "17:50", "19:45"),
            ),
        jumuah =
            if (friday) {
                listOf(
                    JumuahShift("Jumu'ah 1", "12:30", "13:00"),
                    JumuahShift("Jumu'ah 2", "13:30", "14:00"),
                )
            } else {
                emptyList()
            },
        dhuhrReplacedByJumuah = friday,
    )

    private val payload =
        SyncPayload(
            masjid = MasjidInfo(timezone = "America/New_York", iqamahAlertLookaheadDays = 7),
            screen = ScreenConfig(takeoverDurationMinutes = 10, takeoverMinutesByPrayer = mapOf("isha" to 15)),
            days = listOf(day("2026-12-03"), day("2026-12-04", friday = true)),
            upcomingIqamahChanges =
                listOf(
                    IqamahChange(date = "2026-12-02", prayer = "isha"),
                    IqamahChange(date = "2026-12-05", prayer = "isha"),
                    IqamahChange(date = "2026-12-20", prayer = "isha"),
                ),
            flyers =
                listOf(
                    Flyer(id = 1, kind = "text"),
                    Flyer(id = 2, kind = "text", endDate = "2026-12-01"),
                    Flyer(id = 3, kind = "text", startDate = "2026-12-10"),
                ),
        )

    private fun at(
        date: String,
        time: String,
    ) = ZonedDateTime.of(
        LocalDate.parse(date),
        PrayerCalculator.parseTime(time)!!,
        zone,
    )

    @Test
    fun countdownTargetsIqamahBetweenAdhanAndIqamah() {
        val now = at("2026-12-03", "14:32").plusSeconds(30)
        val c = PrayerCalculator.countdown(payload, now)!!
        assertEquals("Asr Iqamah in 12m 30s", c.text)
        assertEquals("asr", PrayerCalculator.highlightKey(payload, now))
    }

    @Test
    fun countdownUsesHoursAndRollsToTomorrow() {
        assertEquals(
            "Maghrib Adhan in 1h 25m",
            PrayerCalculator.countdown(payload, at("2026-12-03", "15:00"))!!.text,
        )
        val late = PrayerCalculator.countdown(payload, at("2026-12-03", "22:00"))!!
        assertEquals("2026-12-04", late.event.date.toString())
        assertEquals("Fajr Adhan in 7h 50m", late.text)
        assertEquals(
            "Sunrise in 0m 30s",
            PrayerCalculator.countdown(payload, at("2026-12-03", "07:09").plusSeconds(30))!!.text,
        )
    }

    @Test
    fun fridayReplacesDhuhrIqamahWithJumuah() {
        val events = PrayerCalculator.eventsFor(payload.days[1], zone)
        assertTrue(events.none { it.key == "dhuhr" && it.type == EventType.IQAMAH })
        assertTrue(events.any { it.key == "dhuhr" && it.type == EventType.ADHAN })
        assertEquals(2, events.count { it.key == "jumuah" })
        // Jumu'ah counts down to the khutbah start (its only time on the TV).
        val c = PrayerCalculator.countdown(payload, at("2026-12-04", "12:15"))!!
        assertEquals("Jumu'ah 1 in 15m 00s", c.text)
        assertEquals("jumuah", PrayerCalculator.highlightKey(payload, at("2026-12-04", "12:15")))
        val due = PrayerCalculator.dueEvents(payload, at("2026-12-04", "12:30"), emptySet())
        assertEquals("jumuah", due.single().key)
    }

    @Test
    fun dueEventsFireOnceWithinWindow() {
        val now = at("2026-12-03", "19:45").plusSeconds(5)
        val due = PrayerCalculator.dueEvents(payload, now, emptySet())
        assertEquals(listOf("isha"), due.map { it.key })
        assertEquals(EventType.IQAMAH, due[0].type)
        assertEquals(15, PrayerCalculator.takeoverMinutes(payload, due[0]))
        assertTrue(PrayerCalculator.dueEvents(payload, now, setOf(due[0].id)).isEmpty())
        assertTrue(PrayerCalculator.dueEvents(payload, now.plusSeconds(70), emptySet()).isEmpty())
        assertTrue(PrayerCalculator.dueEvents(payload, at("2026-12-03", "07:10"), emptySet()).isEmpty()) // sunrise silent
        val asrAdhan = PrayerCalculator.dueEvents(payload, at("2026-12-03", "14:20"), emptySet())
        assertEquals(EventType.ADHAN, asrAdhan.single().type)
        assertEquals(10, PrayerCalculator.takeoverMinutes(payload, asrAdhan.single()))
    }

    @Test
    fun timezoneIsMasjidZoneNotDeviceZone() {
        // 00:45 UTC on Dec 4 is 19:45 on Dec 3 in New York.
        val utc = ZonedDateTime.of(2026, 12, 4, 0, 45, 10, 0, ZoneId.of("UTC"))
        val due = PrayerCalculator.dueEvents(payload, utc, emptySet())
        assertEquals("2026-12-03:isha:isha:IQAMAH", due.single().id)
    }

    @Test
    fun filtersStaleChangesAndFlyers() {
        val today = LocalDate.parse("2026-12-03")
        assertEquals(listOf("2026-12-05"), PrayerCalculator.upcomingChanges(payload, today).map { it.date })
        assertEquals(listOf(1), PrayerCalculator.activeFlyers(payload, today).map { it.id })
    }

    @Test
    fun formattingAndMissingDays() {
        assertEquals("7:45 PM", PrayerCalculator.displayTime("19:45", use24h = false))
        assertEquals("19:45", PrayerCalculator.displayTime("19:45", use24h = true))
        assertEquals("—", PrayerCalculator.displayTime(null, use24h = true))
        assertEquals("0m 00s", PrayerCalculator.formatDuration(Duration.ofSeconds(-5)))
        assertNull(PrayerCalculator.countdown(payload, at("2026-12-10", "10:00")))
    }

    @Test
    fun tableSwitchesToTomorrowAfterIshaIqamah() {
        val (before, t1) = PrayerCalculator.tableDay(payload, at("2026-12-03", "19:44"))!!
        assertEquals("2026-12-03", before.date)
        assertEquals(false, t1)
        val (after, t2) = PrayerCalculator.tableDay(payload, at("2026-12-03", "19:45"))!!
        assertEquals("2026-12-04", after.date)
        assertEquals(true, t2)
        // No data for the day after: keep showing today.
        assertEquals("2026-12-04", PrayerCalculator.tableDay(payload, at("2026-12-04", "21:00"))!!.first.date)
    }

    private val ramadanPayload =
        payload.copy(
            days =
                listOf(
                    day("2026-12-03").copy(ramadan = RamadanDay(day = 27, of = 30, imsak = "05:40", taraweeh = "20:30")),
                    day("2026-12-04").copy(ramadan = RamadanDay(day = 28, of = 30, imsak = "05:41", taraweeh = "20:30")),
                ),
            ramadan = RamadanInfo(start = "2026-11-07", days = 30, eidDate = "2026-12-07", eidTimes = listOf("08:00")),
        )

    @Test
    fun ramadanCountdownsReplaceTheNormalOne() {
        assertEquals("imsak", PrayerCalculator.ramadanCountdown(ramadanPayload, at("2026-12-03", "04:10"))!!.event.key)
        assertNull(PrayerCalculator.ramadanCountdown(ramadanPayload, at("2026-12-03", "12:00")))
        val iftar = PrayerCalculator.ramadanCountdown(ramadanPayload, at("2026-12-03", "15:30"))!!
        assertEquals("iftar", iftar.event.key)
        assertTrue(iftar.text.startsWith("Iftar in 55m"))
        assertNull(PrayerCalculator.ramadanCountdown(ramadanPayload, at("2026-12-03", "14:50")))
        assertEquals("taraweeh", PrayerCalculator.ramadanCountdown(ramadanPayload, at("2026-12-03", "19:50"))!!.event.key)
        assertNull(PrayerCalculator.ramadanCountdown(payload, at("2026-12-03", "15:30")))
    }

    @Test
    fun ramadanKeepsTonightsTableUntilTaraweehAndAddsSlides() {
        assertEquals("2026-12-03", PrayerCalculator.tableDay(ramadanPayload, at("2026-12-03", "20:00"))!!.first.date)
        assertEquals("2026-12-04", PrayerCalculator.tableDay(ramadanPayload, at("2026-12-03", "20:30"))!!.first.date)
        assertEquals("Ramadan Mubarak · Day 27 of 30", PrayerCalculator.specialDayLabel(ramadanPayload.days[0]))
        val kinds = PrayerCalculator.builtInSlides(ramadanPayload, LocalDate.parse("2026-12-03")).map { it.kind }
        assertEquals(listOf("ramadan_week", "eid"), kinds)
        assertEquals(2, PrayerCalculator.ramadanWeek(ramadanPayload, LocalDate.parse("2026-12-03")).size)
        assertTrue(PrayerCalculator.builtInSlides(payload, LocalDate.parse("2026-12-03")).isEmpty())
    }

    @Test
    fun everydayCountdownTargetsTheNextIqamah() {
        val c = PrayerCalculator.iqamahCountdown(payload, at("2026-12-03", "12:00"))!!
        assertEquals("dhuhr", c.event.key)
        assertTrue(c.text.startsWith("Dhuhr Iqamah in 1h 30m"))
        // After Isha Iqamah it counts to tomorrow's Fajr Iqamah.
        assertEquals("fajr", PrayerCalculator.iqamahCountdown(payload, at("2026-12-03", "20:00"))!!.event.key)
    }

    @Test
    fun bigCountdownOnlyInTheLastMinutes() {
        assertNull(PrayerCalculator.bigIqamahCountdown(payload, at("2026-12-03", "13:20")))
        val big = PrayerCalculator.bigIqamahCountdown(payload, at("2026-12-03", "13:26"))!!
        assertEquals("dhuhr", big.event.key)
        assertEquals("4:00", PrayerCalculator.formatMinSec(big.remaining))
        val off = payload.copy(masjid = payload.masjid.copy(iqamahCountdownMinutes = 0))
        assertNull(PrayerCalculator.bigIqamahCountdown(off, at("2026-12-03", "13:26")))
    }

    @Test
    fun `countdown label is the text without its duration`() {
        val c = PrayerCalculator.iqamahCountdown(payload, at("2026-12-03", "17:55"))!!
        assertEquals("Isha Iqamah in", PrayerCalculator.countdownLabel(c))
        assertEquals(c.text, PrayerCalculator.countdownLabel(c) + " " + PrayerCalculator.formatDuration(c.remaining))
    }

    @Test
    fun `one Jumuah shift goes in the large table, several stay in the bar`() {
        val friday = day("2026-12-04", friday = true)
        val one = friday.copy(jumuah = listOf(JumuahShift("Jumu'ah", "13:15", "13:45")))
        assertEquals("13:15", PrayerCalculator.jumuahInTable(one)?.khutbah)
        assertNull(PrayerCalculator.jumuahInTable(friday))
        assertNull(PrayerCalculator.jumuahInTable(day("2026-12-03")))
        assertNull(PrayerCalculator.jumuahInTable(null))
    }
}
