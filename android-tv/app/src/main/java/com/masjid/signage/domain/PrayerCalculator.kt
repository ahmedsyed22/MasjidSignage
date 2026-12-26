package com.masjid.signage.domain

import com.masjid.signage.data.DaySchedule
import com.masjid.signage.data.Flyer
import com.masjid.signage.data.IqamahChange
import com.masjid.signage.data.JumuahShift
import com.masjid.signage.data.SyncPayload
import java.time.Duration
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneId
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale

enum class EventType { ADHAN, IQAMAH, SUNRISE }

/** One moment in the day that the TV reacts to (countdown target, audio, takeover). */
data class PrayerEvent(
    val date: LocalDate,
    /** fajr, dhuhr, asr, maghrib, isha, sunrise or jumuah */
    val key: String,
    val name: String,
    val type: EventType,
    val time: ZonedDateTime,
) {
    /** Unique per day, used for duplicate-trigger protection. */
    val id: String get() = "$date:$key:${name.lowercase(Locale.US)}:$type"
}

data class Countdown(
    val event: PrayerEvent,
    val remaining: Duration,
    val text: String,
)

/**
 * Pure schedule logic (no Android dependencies) so it can be unit-tested on the JVM.
 * All times are interpreted in the masjid's timezone from the payload.
 */
object PrayerCalculator {
    /** How long after an event's exact second it may still fire (covers a busy main thread). */
    val TRIGGER_WINDOW: Duration = Duration.ofSeconds(60)

    fun zoneOf(payload: SyncPayload?): ZoneId =
        runCatching { ZoneId.of(payload?.masjid?.timezone ?: "") }.getOrDefault(ZoneId.systemDefault())

    fun dayFor(
        payload: SyncPayload?,
        date: LocalDate,
    ): DaySchedule? = payload?.days?.firstOrNull { it.date == date.toString() }

    fun parseTime(hhmm: String): LocalTime? =
        runCatching {
            val parts = hhmm.trim().split(":")
            LocalTime.of(parts[0].toInt(), parts[1].take(2).toInt())
        }.getOrNull()

    /** Every event of one day, sorted by time. */
    fun eventsFor(
        day: DaySchedule,
        zone: ZoneId,
    ): List<PrayerEvent> {
        val date = LocalDate.parse(day.date)

        fun at(hhmm: String?): ZonedDateTime? = hhmm?.let { parseTime(it) }?.let { ZonedDateTime.of(date, it, zone) }

        val events = mutableListOf<PrayerEvent>()
        for (p in day.prayers) {
            if (p.key == "sunrise") {
                at(p.adhan)?.let { events += PrayerEvent(date, p.key, p.name, EventType.SUNRISE, it) }
                continue
            }
            at(p.adhan)?.let { events += PrayerEvent(date, p.key, p.name, EventType.ADHAN, it) }
            val skipIqamah = p.key == "dhuhr" && day.dhuhrReplacedByJumuah
            if (!skipIqamah) {
                at(p.iqamah)?.let { events += PrayerEvent(date, p.key, p.name, EventType.IQAMAH, it) }
            }
        }
        if (day.dhuhrReplacedByJumuah) {
            for (j in day.jumuah) {
                at(j.khutbah)?.let { events += PrayerEvent(date, "jumuah", j.label, EventType.IQAMAH, it) }
            }
        }
        return events.sortedBy { it.time }
    }

    /** The next event strictly after [now], looking at today and tomorrow. */
    fun nextEvent(
        payload: SyncPayload?,
        now: ZonedDateTime,
    ): PrayerEvent? {
        val zone = zoneOf(payload)
        val today = now.withZoneSameInstant(zone).toLocalDate()
        for (offset in 0L..1L) {
            val day = dayFor(payload, today.plusDays(offset)) ?: continue
            eventsFor(day, zone).firstOrNull { it.time.isAfter(now) }?.let { return it }
        }
        return null
    }

    /**
     * Row to highlight: the prayer whose Adhan or Iqamah comes next. Between a prayer's
     * Adhan and Iqamah the highlighted row is that (current) prayer. Returns "jumuah" on
     * Fridays when a Jumu'ah shift is next.
     */
    fun highlightKey(
        payload: SyncPayload?,
        now: ZonedDateTime,
    ): String? {
        val next = nextEvent(payload, now) ?: return null
        return if (next.type == EventType.SUNRISE) "sunrise" else next.key
    }

    fun countdown(
        payload: SyncPayload?,
        now: ZonedDateTime,
    ): Countdown? {
        val next = nextEvent(payload, now) ?: return null
        val remaining = Duration.between(now, next.time)
        val label =
            when {
                next.type == EventType.SUNRISE -> "Sunrise"
                next.key == "jumuah" -> next.name
                next.type == EventType.IQAMAH -> "${next.name} Iqamah"
                else -> "${next.name} Adhan"
            }
        return Countdown(next, remaining, "$label in ${formatDuration(remaining)}")
    }

    /**
     * Countdown to the next Iqamah (the Jumu'ah khutbah on Fridays): "Dhuhr Iqamah in 1h 28m".
     * This is the everyday countdown; sunrise and Adhan times are not counted down to.
     */
    fun iqamahCountdown(
        payload: SyncPayload?,
        now: ZonedDateTime,
    ): Countdown? {
        val zone = zoneOf(payload)
        val today = now.withZoneSameInstant(zone).toLocalDate()
        for (offset in 0L..1L) {
            val day = dayFor(payload, today.plusDays(offset)) ?: continue
            val next = eventsFor(day, zone).firstOrNull { it.type == EventType.IQAMAH && it.time.isAfter(now) } ?: continue
            val remaining = Duration.between(now, next.time)
            val label = if (next.key == "jumuah") next.name else "${next.name} Iqamah"
            return Countdown(next, remaining, "$label in ${formatDuration(remaining)}")
        }
        return null
    }

    /** The next Iqamah when it is within the admin's "big countdown" minutes (0 = off), else null. */
    fun bigIqamahCountdown(
        payload: SyncPayload?,
        now: ZonedDateTime,
    ): Countdown? {
        val minutes = payload?.masjid?.iqamahCountdownMinutes ?: 0
        if (minutes <= 0) return null
        val c = iqamahCountdown(payload, now) ?: return null
        return if (c.remaining <= Duration.ofMinutes(minutes.toLong())) c else null
    }

    /** "4:32" for the big countdown. */
    fun formatMinSec(d: Duration): String {
        val s = d.seconds.coerceAtLeast(0)
        return "%d:%02d".format(s / 60, s % 60)
    }

    /**
     * Ramadan countdowns that replace the normal one: "Iftar in …" in the last
     * [IFTAR_COUNTDOWN_MINUTES] before Maghrib, "Taraweeh in …" between Isha Iqamah and
     * Taraweeh, and "Suhoor ends (Imsak) in …" from midnight until Imsak.
     * Returns null outside those windows (or outside Ramadan). [Countdown.event] key is
     * "iftar", "taraweeh" or "imsak".
     */
    fun ramadanCountdown(
        payload: SyncPayload?,
        now: ZonedDateTime,
    ): Countdown? {
        val zone = zoneOf(payload)
        val local = now.withZoneSameInstant(zone)
        val date = local.toLocalDate()
        val day = dayFor(payload, date) ?: return null
        val ramadan = day.ramadan ?: return null

        fun at(hhmm: String?): ZonedDateTime? = hhmm?.let { parseTime(it) }?.let { ZonedDateTime.of(date, it, zone) }

        fun make(
            key: String,
            label: String,
            target: ZonedDateTime,
        ): Countdown {
            val remaining = Duration.between(now, target)
            return Countdown(PrayerEvent(date, key, label, EventType.ADHAN, target), remaining, "$label in ${formatDuration(remaining)}")
        }
        at(ramadan.imsak)?.let { imsak -> if (now.isBefore(imsak)) return make("imsak", "Suhoor ends (Imsak)", imsak) }
        val maghrib = at(day.prayers.firstOrNull { it.key == "maghrib" }?.adhan)
        if (maghrib != null &&
            now.isBefore(maghrib) &&
            Duration.between(now, maghrib) <= Duration.ofMinutes(IFTAR_COUNTDOWN_MINUTES)
        ) {
            return make("iftar", "Iftar", maghrib)
        }
        val isha = day.prayers.firstOrNull { it.key == "isha" }
        val ishaIqamah = at(isha?.iqamah ?: isha?.adhan)
        val taraweeh = at(ramadan.taraweeh)
        if (ishaIqamah != null && taraweeh != null && !now.isBefore(ishaIqamah) && now.isBefore(taraweeh)) {
            return make("taraweeh", "Taraweeh", taraweeh)
        }
        return null
    }

    /** Header line during Ramadan/Eid ("Ramadan Mubarak · Day 12 of 30", "Eid Mubarak"), else null. */
    fun specialDayLabel(day: DaySchedule?): String? {
        day ?: return null
        if (day.eid != null) return "Eid Mubarak"
        val r = day.ramadan ?: return null
        return if (r.day != null) "Ramadan Mubarak · Day ${r.day} of ${r.of}" else "Ramadan Mubarak"
    }

    const val IFTAR_COUNTDOWN_MINUTES = 90L

    /** "Isha Iqamah in", the countdown text without its duration (which the large layout shows on the right). */
    fun countdownLabel(countdown: Countdown): String = countdown.text.removeSuffix(formatDuration(countdown.remaining)).trimEnd()

    /**
     * The shift shown inside the large table's Dhuhr row on Fridays. Null on other days, and with
     * several shifts, which need the Jumu'ah bar to list them all.
     */
    fun jumuahInTable(day: DaySchedule?): JumuahShift? = if (day?.dhuhrReplacedByJumuah == true) day.jumuah.singleOrNull() else null

    /** "12m 30s" under an hour, "1h 05m" otherwise. */
    fun formatDuration(d: Duration): String {
        val total = d.seconds.coerceAtLeast(0)
        val h = total / 3600
        val m = (total % 3600) / 60
        val s = total % 60
        return if (h > 0) {
            String.format(Locale.US, "%dh %02dm", h, m)
        } else {
            String.format(Locale.US, "%dm %02ds", m, s)
        }
    }

    /**
     * Events whose exact time has just passed (within [TRIGGER_WINDOW]) and that have
     * not fired yet. The caller records their ids so they never fire twice.
     */
    fun dueEvents(
        payload: SyncPayload?,
        now: ZonedDateTime,
        alreadyFired: Set<String>,
    ): List<PrayerEvent> {
        val zone = zoneOf(payload)
        val today = now.withZoneSameInstant(zone).toLocalDate()
        val result = mutableListOf<PrayerEvent>()
        // Yesterday is included so an event at 23:59:30 still fires just after midnight.
        for (offset in -1L..0L) {
            val day = dayFor(payload, today.plusDays(offset)) ?: continue
            for (e in eventsFor(day, zone)) {
                if (e.type == EventType.SUNRISE || e.id in alreadyFired) continue
                val elapsed = Duration.between(e.time, now)
                if (!elapsed.isNegative && elapsed < TRIGGER_WINDOW) result += e
            }
        }
        return result
    }

    fun takeoverMinutes(
        payload: SyncPayload,
        event: PrayerEvent,
    ): Int {
        val screen = payload.screen
        return (screen.takeoverMinutesByPrayer[event.key] ?: screen.takeoverDurationMinutes).coerceIn(1, 120)
    }

    /**
     * Day shown in the prayer table. After tonight's Isha Iqamah (or Adhan if it has none)
     * the table switches to tomorrow, so people leaving the masjid see tomorrow's Fajr.
     * Returns the day and whether it is tomorrow.
     */
    fun tableDay(
        payload: SyncPayload?,
        now: ZonedDateTime,
    ): Pair<DaySchedule, Boolean>? {
        val zone = zoneOf(payload)
        val local = now.withZoneSameInstant(zone)
        val today = dayFor(payload, local.toLocalDate()) ?: return null
        val isha = today.prayers.firstOrNull { it.key == "isha" } ?: return today to false
        val ishaAt = parseTime(isha.iqamah ?: isha.adhan) ?: return today to false
        // In Ramadan keep tonight's table (with its Taraweeh row) until Taraweeh starts.
        val taraweehAt = today.ramadan?.taraweeh?.let { parseTime(it) }
        val switchAt = if (taraweehAt != null && taraweehAt.isAfter(ishaAt)) taraweehAt else ishaAt
        if (!local.toLocalTime().isBefore(switchAt)) {
            dayFor(payload, local.toLocalDate().plusDays(1))?.let { return it to true }
        }
        return today to false
    }

    /** Upcoming changes still in the future relative to today (the cache may be days old). */
    fun upcomingChanges(
        payload: SyncPayload?,
        today: LocalDate,
    ): List<IqamahChange> {
        payload ?: return emptyList()
        val last = today.plusDays(payload.masjid.iqamahAlertLookaheadDays.toLong())
        return payload.upcomingIqamahChanges.filter {
            val d = runCatching { LocalDate.parse(it.date) }.getOrNull() ?: return@filter false
            d.isAfter(today) && !d.isAfter(last)
        }
    }

    /** Flyers whose date window includes today (re-checked on the TV for offline days). */
    fun activeFlyers(
        payload: SyncPayload?,
        today: LocalDate,
    ): List<Flyer> {
        payload ?: return emptyList()
        val t = today.toString()
        return payload.flyers.filter { f ->
            (f.startDate.isNullOrEmpty() || f.startDate <= t) && (f.endDate.isNullOrEmpty() || f.endDate >= t)
        }
    }

    const val RAMADAN_WEEK_SLIDE_ID = -3
    const val EID_SLIDE_ID = -4

    /**
     * Slides the TV adds by itself: the 7-day Imsak/Iftar timetable during Ramadan, and the
     * Eid prayer times from Ramadan day 27 (once the times are set) through Eid day.
     */
    fun builtInSlides(
        payload: SyncPayload?,
        today: LocalDate,
    ): List<Flyer> {
        val day = dayFor(payload, today) ?: return emptyList()
        val result = mutableListOf<Flyer>()
        if (day.ramadan != null) result += Flyer(id = RAMADAN_WEEK_SLIDE_ID, kind = "ramadan_week", slideSeconds = 15)
        val eidTimesKnown = payload?.ramadan?.eidTimes?.isNotEmpty() == true
        val nearEid = (day.ramadan?.day ?: 0) >= 27 || day.eid != null
        if (eidTimesKnown && nearEid) result += Flyer(id = EID_SLIDE_ID, kind = "eid", slideSeconds = 12)
        return result
    }

    /** Ramadan days from [today] on (up to [count]) for the timetable slide: date, Imsak, Iftar (Maghrib). */
    fun ramadanWeek(
        payload: SyncPayload?,
        today: LocalDate,
        count: Int = 7,
    ): List<Triple<LocalDate, String?, String?>> =
        (0 until count).mapNotNull { i ->
            val d = today.plusDays(i.toLong())
            val day = dayFor(payload, d) ?: return@mapNotNull null
            val r = day.ramadan ?: return@mapNotNull null
            Triple(d, r.imsak, day.prayers.firstOrNull { it.key == "maghrib" }?.adhan)
        }

    private val fmt12 = DateTimeFormatter.ofPattern("h:mm a", Locale.US)
    private val fmt24 = DateTimeFormatter.ofPattern("HH:mm", Locale.US)

    fun displayTime(
        hhmm: String?,
        use24h: Boolean,
    ): String {
        val t = hhmm?.let { parseTime(it) } ?: return "—"
        return t.format(if (use24h) fmt24 else fmt12)
    }
}
