package com.masjid.signage.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** Mirrors docs/API_CONTRACT.md (schema_version 1). Unknown fields are ignored. */
@Serializable
data class SyncPayload(
    @SerialName("schema_version") val schemaVersion: Int = 1,
    @SerialName("generated_at") val generatedAt: String = "",
    @SerialName("config_hash") val configHash: String = "",
    val masjid: MasjidInfo = MasjidInfo(),
    val screen: ScreenConfig = ScreenConfig(),
    val audio: AudioUrls = AudioUrls(),
    val hijri: HijriInfo = HijriInfo(),
    val days: List<DaySchedule> = emptyList(),
    val jumuah: List<JumuahShift> = emptyList(),
    @SerialName("upcoming_iqamah_changes") val upcomingIqamahChanges: List<IqamahChange> = emptyList(),
    val flyers: List<Flyer> = emptyList(),
    @SerialName("donation_methods") val donationMethods: List<DonationMethod> = emptyList(),
    @SerialName("donation_url") val donationUrl: String = "",
    @SerialName("donation_label") val donationLabel: String = "",
    /** Latest TV app on the server; installed overnight when newer than this build. */
    @SerialName("app_update") val appUpdate: AppUpdate? = null,
    /** Ramadan summary (null when Ramadan mode is off). Per-day details are on each DaySchedule. */
    val ramadan: RamadanInfo? = null,
    /** Colour theme for this screen (null from servers before 1.6.0: Emerald). */
    val theme: ThemeInfo? = null,
)

/** A colour theme: role name ("accent", "bg_top"...) to "#RRGGBB" or "#AARRGGBB". */
@Serializable
data class ThemeInfo(
    val id: String = "emerald",
    val name: String = "",
    /** false for light themes: dark text, and the normal (not white) logo. */
    val dark: Boolean = true,
    val colors: Map<String, String> = emptyMap(),
)

@Serializable
data class RamadanInfo(
    val mode: String = "auto",
    val start: String? = null,
    val days: Int = 30,
    @SerialName("eid_date") val eidDate: String? = null,
    @SerialName("eid_times") val eidTimes: List<String> = emptyList(),
)

@Serializable
data class RamadanDay(
    /** Day number 1..30, or null when previewing outside the dates. */
    val day: Int? = null,
    val of: Int = 30,
    val imsak: String? = null,
    val taraweeh: String? = null,
)

@Serializable
data class EidDay(
    val times: List<String> = emptyList(),
)

@Serializable
data class AppUpdate(
    @SerialName("version_code") val versionCode: Int,
    @SerialName("version_name") val versionName: String = "",
    val url: String = "",
    val sha256: String = "",
)

@Serializable
data class MasjidInfo(
    val name: String = "Masjid",
    val timezone: String = "America/New_York",
    @SerialName("ticker_message") val tickerMessage: String = "",
    /** Big gold countdown this many minutes before each Iqamah (0 = off). */
    @SerialName("iqamah_countdown_minutes") val iqamahCountdownMinutes: Int = 5,
    @SerialName("iqamah_countdown_message") val iqamahCountdownMessage: String = "",
    @SerialName("takeover_message") val takeoverMessage: String = "Please Silence Your Phones & Straighten the Rows",
    @SerialName("welcome_title") val welcomeTitle: String = "Welcome",
    @SerialName("welcome_text") val welcomeText: String = "",
    @SerialName("iqamah_alert_lookahead_days") val iqamahAlertLookaheadDays: Int = 7,
    @SerialName("logo_url") val logoUrl: String? = null,
    /** White version of the logo for the dark TV background. */
    @SerialName("logo_on_dark_url") val logoOnDarkUrl: String? = null,
)

@Serializable
data class ScreenConfig(
    @SerialName("screen_code") val screenCode: String = "",
    val name: String = "",
    val location: String = "",
    @SerialName("enable_iqamah_takeover") val enableIqamahTakeover: Boolean = true,
    @SerialName("takeover_duration_minutes") val takeoverDurationMinutes: Int = 10,
    @SerialName("takeover_minutes_by_prayer") val takeoverMinutesByPrayer: Map<String, Int> = emptyMap(),
    @SerialName("adhan_audio_mode") val adhanAudioMode: String = "off",
    @SerialName("iqamah_audio_mode") val iqamahAudioMode: String = "off",
    @SerialName("volume_percent") val volumePercent: Int = 80,
    @SerialName("force_refresh") val forceRefresh: Boolean = false,
    /** landscape, portrait_cw (TV turned clockwise) or portrait_ccw. */
    val orientation: String = "landscape",
    /** false = no flyer slideshow: the prayer times take the whole screen. */
    @SerialName("show_flyers") val showFlyers: Boolean = true,
    /** Portrait with flyers: seconds the prayer-times page shows before the next flyer. */
    @SerialName("times_page_seconds") val timesPageSeconds: Int = 30,
    /** Off = no donation QR row on this TV. */
    @SerialName("show_donations") val showDonations: Boolean = true,
    /** Off = no ticker (including the ticker message), no announcement slides or box. */
    @SerialName("show_announcements") val showAnnouncements: Boolean = true,
    /** Portrait only: extra-large prayer times, Iqamah biggest, no AM/PM in the table (off for older servers). */
    @SerialName("large_times") val largeTimes: Boolean = false,
)

@Serializable
data class AudioUrls(
    @SerialName("adhan_chime_url") val adhanChimeUrl: String? = null,
    @SerialName("adhan_full_url") val adhanFullUrl: String? = null,
    @SerialName("iqamah_chime_url") val iqamahChimeUrl: String? = null,
)

@Serializable
data class HijriInfo(
    val offset: Int = 0,
    val today: String = "",
)

@Serializable
data class DaySchedule(
    val date: String,
    val weekday: String = "",
    @SerialName("is_friday") val isFriday: Boolean = false,
    val hijri: String = "",
    val prayers: List<PrayerTime> = emptyList(),
    val jumuah: List<JumuahShift> = emptyList(),
    @SerialName("dhuhr_replaced_by_jumuah") val dhuhrReplacedByJumuah: Boolean = false,
    val ramadan: RamadanDay? = null,
    val eid: EidDay? = null,
)

@Serializable
data class PrayerTime(
    val key: String,
    val name: String,
    val adhan: String,
    val iqamah: String? = null,
)

@Serializable
data class JumuahShift(
    val label: String,
    val khutbah: String,
    val iqamah: String,
)

@Serializable
data class IqamahChange(
    val date: String,
    /** iqamah (one prayer's Iqamah changes) or adhan (clock change moves every Adhan). */
    val kind: String = "iqamah",
    val prayer: String,
    @SerialName("prayer_name") val prayerName: String = "",
    @SerialName("old_iqamah") val oldIqamah: String = "",
    @SerialName("new_iqamah") val newIqamah: String = "",
    @SerialName("single_day") val singleDay: Boolean = false,
    val message: String = "",
)

@Serializable
data class Flyer(
    val id: Int,
    val kind: String,
    val title: String = "",
    @SerialName("image_url") val imageUrl: String? = null,
    val text: String? = null,
    @SerialName("slide_seconds") val slideSeconds: Int = 10,
    val hash: String = "",
    @SerialName("start_date") val startDate: String? = null,
    @SerialName("end_date") val endDate: String? = null,
    /** Announcements can be ticker-only; the server already adds ticker ones to the ticker text. */
    val slide: Boolean = true,
    val ticker: Boolean = false,
)

@Serializable
data class PairRequest(
    @SerialName("screen_code") val screenCode: String,
    val pin: String,
)

@Serializable
data class PairResponse(
    @SerialName("screen_code") val screenCode: String,
    @SerialName("api_key") val apiKey: String,
    @SerialName("screen_name") val screenName: String = "",
)

@Serializable
data class Heartbeat(
    @SerialName("app_version") val appVersion: String,
    @SerialName("ip_address") val ipAddress: String,
    /** Last crash since the previous successful sync (left out when there was none). */
    @SerialName("crash_at") val crashAt: String? = null,
    @SerialName("crash_report") val crashReport: String? = null,
)

@Serializable
data class DonationMethod(
    val id: Int = 0,
    val label: String,
    val url: String,
)
