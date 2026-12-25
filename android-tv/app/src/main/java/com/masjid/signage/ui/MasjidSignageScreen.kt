package com.masjid.signage.ui

import androidx.compose.animation.Crossfade
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.basicMarquee
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.State
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextMeasurer
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.tv.material3.LocalTextStyle
import androidx.tv.material3.Text
import coil.compose.AsyncImage
import coil.compose.SubcomposeAsyncImage
import coil.request.ImageRequest
import com.masjid.signage.data.DaySchedule
import com.masjid.signage.data.DonationMethod
import com.masjid.signage.data.Flyer
import com.masjid.signage.data.IqamahChange
import com.masjid.signage.data.JumuahShift
import com.masjid.signage.data.PrayerTime
import com.masjid.signage.data.SyncPayload
import com.masjid.signage.domain.Countdown
import com.masjid.signage.domain.PrayerCalculator
import com.masjid.signage.ui.theme.MasjidColors
import com.masjid.signage.ui.theme.themedLogo
import java.time.LocalDate
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.random.Random
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.StateFlow

/**
 * 10-foot layout. Landscape (960x540 dp at 1080p): left ~42% clock, dates and prayer table;
 * right ~58% flyers with a QR + ticker strip. Portrait (TV on its side, 540x960 dp after
 * rotation): the same blocks stacked top to bottom.
 * 5% overscan-safe margins. The whole layout drifts a few dp every few minutes
 * to protect TVs from burn-in.
 */
@Composable
fun MasjidSignageScreen(
    payload: SyncPayload?,
    now: StateFlow<ZonedDateTime>,
    clock24h: Boolean,
    online: Boolean,
    muted: Boolean,
    portrait: Boolean = false,
) {
    val nowState = now.collectAsStateWithLifecycle()
    val today by remember { derivedStateOf { nowState.value.toLocalDate() } }
    val day = remember(payload, today) { PrayerCalculator.dayFor(payload, today) }
    // After Isha the table shows tomorrow's times.
    val table by remember(payload) { derivedStateOf { PrayerCalculator.tableDay(payload, nowState.value) } }
    val changes = remember(payload, today) { PrayerCalculator.upcomingChanges(payload, today) }
    val showQr = payload?.screen?.showDonations ?: true
    val showAnnouncements = payload?.screen?.showAnnouncements ?: true
    val flyers =
        remember(payload, today) {
            PrayerCalculator
                .activeFlyers(payload, today)
                .filter { it.slide && (showAnnouncements || it.kind != "text") } + PrayerCalculator.builtInSlides(payload, today)
        }
    val bigCountdown by remember(payload) { derivedStateOf { PrayerCalculator.bigIqamahCountdown(payload, nowState.value) } }
    val highlight by remember(payload) {
        derivedStateOf { PrayerCalculator.highlightKey(payload, nowState.value) }
    }

    var drift by remember { mutableStateOf(Pair(0, 0)) }
    LaunchedEffect(Unit) {
        while (true) {
            delay(DRIFT_INTERVAL_MS)
            drift = Pair(Random.nextInt(-8, 9), Random.nextInt(-5, 6))
        }
    }
    val dx by animateDpAsState(drift.first.dp, tween(4000), label = "driftX")
    val dy by animateDpAsState(drift.second.dp, tween(4000), label = "driftY")

    val outer =
        Modifier
            .fillMaxSize()
            .padding(horizontal = if (portrait) 27.dp else 48.dp, vertical = if (portrait) 48.dp else 27.dp)
            .offset(dx, dy)
    // Extra-large times (portrait): smaller margins, still wider than the drift. Flyer pages keep the normal ones.
    val timesOuter =
        if (portrait && payload?.screen?.largeTimes == true) {
            Modifier.fillMaxSize().padding(horizontal = 20.dp, vertical = 32.dp).offset(dx, dy)
        } else {
            outer
        }

    val showFlyers = payload?.screen?.showFlyers ?: true
    if (!showFlyers) {
        // Flyers off: the newest text announcement still shows, as a box.
        val announcement = if (showAnnouncements) flyers.filter { it.kind == "text" }.maxByOrNull { it.id } else null
        TimesOnlyLayout(timesOuter, portrait, payload, nowState, day, table, highlight, changes, clock24h, online, muted, announcement)
    } else if (portrait) {
        // Portrait: whole-screen pages in turn (prayer times, then each flyer) instead of a split screen.
        PortraitRotation(outer, timesOuter, payload, nowState, day, table, highlight, changes, flyers, clock24h, online, muted)
    } else {
        Row(outer, horizontalArrangement = Arrangement.spacedBy(22.dp)) {
            InfoPanel(
                Modifier.weight(0.42f).fillMaxHeight(),
                payload,
                nowState,
                day,
                table,
                highlight,
                changes,
                clock24h,
                online,
                muted,
            )
            Column(
                Modifier
                    .weight(0.58f)
                    .fillMaxHeight(),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                val big = bigCountdown
                if (big != null) {
                    // Last minutes before Iqamah: the big countdown takes the flyer's place.
                    BigIqamahCountdown(Modifier.weight(1f).fillMaxWidth(), big, payload, timeSize = 150.sp)
                } else {
                    FlyerPanel(Modifier.weight(1f).fillMaxWidth(), payload, flyers, changes, clock24h)
                }
                if (showQr) DonationRow(Modifier.fillMaxWidth().height(104.dp), payload, compact = true)
                if (showAnnouncements) TickerBox(payload?.masjid?.tickerMessage.orEmpty(), Modifier.fillMaxWidth().height(36.dp))
            }
        }
    }
}

/**
 * "Flyers off" layout: no slideshow, so the prayer table gets the space and larger text.
 * Landscape: clock, countdown, alerts and QR codes on the left, a big table on the right.
 * Portrait: one tall column with a big table.
 */
@Composable
private fun TimesOnlyLayout(
    outer: Modifier,
    portrait: Boolean,
    payload: SyncPayload?,
    nowState: State<ZonedDateTime>,
    day: DaySchedule?,
    table: Pair<DaySchedule, Boolean>?,
    highlight: String?,
    changes: List<IqamahChange>,
    clock24h: Boolean,
    online: Boolean,
    muted: Boolean,
    announcement: Flyer? = null,
) {
    val ticker = payload?.masjid?.tickerMessage.orEmpty()
    val showQr = payload?.screen?.showDonations ?: true
    val showTicker = payload?.screen?.showAnnouncements ?: true
    if (portrait) {
        // Nothing below the table: the prayer times take the whole screen with the largest text.
        val full = !showQr && !showTicker
        Column(outer, verticalArrangement = Arrangement.spacedBy(12.dp)) {
            InfoPanel(
                Modifier.weight(1f).fillMaxWidth(),
                payload,
                nowState,
                day,
                table,
                highlight,
                changes,
                clock24h,
                online,
                muted,
                tableTextScale = if (full) 1.8f else 1.45f,
                portrait = true,
                announcement = announcement,
                large = payload?.screen?.largeTimes == true,
            )
            if (showQr) DonationRow(Modifier.fillMaxWidth().height(110.dp), payload, compact = true)
            if (showTicker) TickerBox(ticker, Modifier.fillMaxWidth().height(36.dp))
        }
        return
    }
    Column(outer, verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Row(Modifier.weight(1f).fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(22.dp)) {
            Column(Modifier.weight(0.4f).fillMaxHeight(), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Header(payload?.masjid?.name ?: "Masjid", payload?.masjid.themedLogo(), online, muted)
                ClockAndDates(
                    nowState,
                    PrayerCalculator.specialDayLabel(day) ?: day?.hijri?.ifBlank { null } ?: payload?.hijri?.today.orEmpty(),
                    clock24h,
                )
                val big = PrayerCalculator.bigIqamahCountdown(payload, nowState.value)
                if (big != null) {
                    BigIqamahCountdown(Modifier.fillMaxWidth(), big, payload, timeSize = 96.sp)
                } else {
                    CountdownCard(payload, nowState)
                }
                announcement?.let { AnnouncementBox(it, maxLines = 3) }
                for (c in changes.take(if (announcement != null) 1 else 2)) UpcomingChangeBox(listOf(c), clock24h, maxLines = 2)
                Spacer(Modifier.weight(1f))
                if (showQr) DonationRow(Modifier.fillMaxWidth().height(150.dp), payload)
            }
            Column(Modifier.weight(0.6f).fillMaxHeight(), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                if (table != null) {
                    val (tableDay, tomorrow) = table
                    val caption = if (tomorrow) "TOMORROW · " + shortDate(tableDay.date) else null
                    PrayerTable(
                        tableDay,
                        highlight,
                        clock24h,
                        Modifier.weight(1f),
                        caption,
                        textScale = if (!showQr && !showTicker) 1.6f else 1.4f,
                    )
                } else {
                    Spacer(Modifier.weight(1f))
                }
                val shifts = table?.first?.jumuah?.takeIf { it.isNotEmpty() } ?: payload?.jumuah.orEmpty()
                if (shifts.isNotEmpty()) JumuahBar(shifts, highlight == "jumuah", clock24h)
            }
        }
        if (showTicker) TickerBox(ticker, Modifier.fillMaxWidth().height(36.dp))
    }
}

/** Masjid name, clock, dates, countdown, prayer table, Jumu'ah bar and change alerts. */
@Composable
private fun InfoPanel(
    modifier: Modifier,
    payload: SyncPayload?,
    nowState: State<ZonedDateTime>,
    day: DaySchedule?,
    table: Pair<DaySchedule, Boolean>?,
    highlight: String?,
    changes: List<IqamahChange>,
    clock24h: Boolean,
    online: Boolean,
    muted: Boolean,
    showChangeAlert: Boolean = true,
    tableTextScale: Float = 1f,
    portrait: Boolean = false,
    announcement: Flyer? = null,
    /** Portrait only: extra-large prayer times. */
    large: Boolean = false,
) {
    val hijri = PrayerCalculator.specialDayLabel(day) ?: day?.hijri?.ifBlank { null } ?: payload?.hijri?.today.orEmpty()
    Column(modifier, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (portrait) {
            // Portrait: name, dates and clock share one block so the table gets the height.
            PortraitTop(payload?.masjid?.name ?: "Masjid", payload?.masjid.themedLogo(), online, muted, nowState, hijri, clock24h, large)
        } else {
            Header(payload?.masjid?.name ?: "Masjid", payload?.masjid.themedLogo(), online, muted)
            ClockAndDates(nowState, hijri, clock24h)
        }
        val big = if (portrait) PrayerCalculator.bigIqamahCountdown(payload, nowState.value) else null
        if (big != null) {
            BigIqamahCountdown(Modifier.fillMaxWidth(), big, payload, timeSize = 120.sp)
        } else if (large) {
            LargeCountdownCard(payload, nowState)
        } else {
            // Portrait: bigger, so it reads from the back of the room (34 when the table fills the screen).
            CountdownCard(payload, nowState, if (!portrait) 22.sp else if (tableTextScale >= 1.7f) 34.sp else 31.sp)
        }
        if (table != null) {
            val (tableDay, tomorrow) = table
            val caption = if (tomorrow) "TOMORROW · " + shortDate(tableDay.date) else null
            if (large) {
                LargePrayerTable(tableDay, highlight, clock24h, Modifier.weight(1f), caption)
            } else {
                PrayerTable(tableDay, highlight, clock24h, Modifier.weight(1f), caption, tableTextScale, bigHeader = portrait)
            }
        } else {
            Box(
                Modifier
                    .weight(1f)
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(14.dp))
                    .background(MasjidColors.Panel),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    if (payload == null) {
                        "Connecting to the masjid server…"
                    } else {
                        "No prayer times for today.\nCheck the internet connection."
                    },
                    color = MasjidColors.TextDim,
                    fontSize = 18.sp,
                    textAlign = TextAlign.Center,
                )
            }
        }
        val shifts = table?.first?.jumuah?.takeIf { it.isNotEmpty() } ?: payload?.jumuah.orEmpty()
        if (large) {
            // On Fridays with one shift the table's Dhuhr row already shows it.
            if (shifts.isNotEmpty() && PrayerCalculator.jumuahInTable(table?.first) == null) {
                LargeJumuahBar(shifts, highlight == "jumuah", clock24h)
            }
        } else if (shifts.isNotEmpty()) {
            JumuahBar(
                shifts,
                highlight == "jumuah",
                clock24h,
                if (portrait) {
                    (
                        if (tableTextScale >
                            1.6f
                        ) {
                            1.5f
                        } else {
                            1.3f
                        }
                    )
                } else {
                    1f
                },
            )
        }
        announcement?.let { AnnouncementBox(it, maxLines = 2) }
        if (showChangeAlert && changes.isNotEmpty()) UpcomingChangeBox(changes, clock24h)
    }
}

@Composable
private fun FlyerPanel(
    modifier: Modifier,
    payload: SyncPayload?,
    flyers: List<Flyer>,
    changes: List<IqamahChange>,
    clock24h: Boolean,
    compact: Boolean = false,
) {
    Box(
        modifier
            .clip(RoundedCornerShape(18.dp))
            .background(MasjidColors.Panel),
    ) {
        FlyerSlideshow(
            payload = payload,
            flyers = flyers,
            welcomeTitle = payload?.masjid?.welcomeTitle.orEmpty(),
            welcomeText = payload?.masjid?.welcomeText.orEmpty(),
            logoUrl = payload?.masjid.themedLogo(),
            changes = changes,
            clock24h = clock24h,
            compact = compact,
        )
    }
}

/** One white card per donation method (Apple/Google Pay, Venmo, Cash App, PayPal…). */
@Composable
private fun DonationRow(
    modifier: Modifier,
    payload: SyncPayload?,
    compact: Boolean = false,
) {
    val methods =
        payload?.donationMethods?.takeIf { it.isNotEmpty() }
            ?: payload?.donationUrl?.takeIf { it.isNotBlank() }?.let { listOf(DonationMethod(label = "Donate", url = it)) }
            ?: emptyList()
    if (methods.isEmpty()) return
    Column(
        modifier
            .clip(RoundedCornerShape(14.dp))
            .background(MasjidColors.Panel)
            .padding(horizontal = 10.dp, vertical = 6.dp),
    ) {
        Text(
            payload?.donationLabel?.ifBlank { null }?.uppercase() ?: "SCAN TO SUPPORT YOUR MASJID",
            color = MasjidColors.Gold,
            fontSize = if (compact) 9.sp else 11.sp,
            fontWeight = FontWeight.Bold,
            letterSpacing = 1.5.sp,
            modifier = Modifier.padding(start = 2.dp, bottom = if (compact) 2.dp else 4.dp),
        )
        Row(Modifier.fillMaxSize(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            for (m in methods.take(6)) {
                Column(
                    Modifier
                        .weight(1f)
                        .fillMaxHeight()
                        .clip(RoundedCornerShape(10.dp))
                        .background(Color.White)
                        .padding(horizontal = 4.dp, vertical = 4.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Text(
                        m.label,
                        color = MasjidColors.QrLabel,
                        fontSize = if (compact) 10.sp else 12.sp,
                        fontWeight = FontWeight.Bold,
                        // Two lines so "Apple Pay / G Pay" fits in narrow cards.
                        maxLines = 2,
                        lineHeight = if (compact) 11.sp else 13.sp,
                        overflow = TextOverflow.Ellipsis,
                        textAlign = TextAlign.Center,
                    )
                    // White card already gives the quiet zone, so no extra frame here.
                    QrCodeImage(m.url, Modifier.weight(1f).aspectRatio(1f), framed = false)
                }
            }
        }
    }
}

private const val DRIFT_INTERVAL_MS = 4 * 60 * 1000L

// ------------------------------------------------------------------- left side

@Composable
private fun Header(
    name: String,
    logoUrl: String?,
    online: Boolean,
    muted: Boolean,
    nameSize: TextUnit = 22.sp,
    logoHeight: Dp = 40.dp,
) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        if (!logoUrl.isNullOrBlank()) {
            AsyncImage(
                model = logoUrl,
                contentDescription = null,
                contentScale = ContentScale.Fit,
                modifier =
                    Modifier
                        .height(logoHeight)
                        .padding(end = 10.dp),
            )
        }
        Text(
            name,
            color = MasjidColors.Gold,
            fontSize = nameSize,
            fontWeight = FontWeight.Bold,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.weight(1f),
        )
        if (muted) Text("MUTED", color = MasjidColors.TextDim, fontSize = 11.sp, modifier = Modifier.padding(end = 10.dp))
        if (!online) {
            Box(Modifier.size(8.dp).clip(CircleShape).background(MasjidColors.Danger))
            Text(" Offline", color = MasjidColors.Danger, fontSize = 11.sp)
        }
    }
}

private fun isSpecial(line: String) = line.startsWith("Ramadan") || line.startsWith("Eid")

/** Hijri date with "AH", or the Ramadan/Eid line as is. */
private fun hijriLine(line: String) = if (isSpecial(line)) line else "$line AH"

/** Portrait header: logo, name and both dates on the left, a large clock on the right. */
@Composable
private fun PortraitTop(
    name: String,
    logoUrl: String?,
    online: Boolean,
    muted: Boolean,
    nowState: State<ZonedDateTime>,
    hijri: String,
    clock24h: Boolean,
    large: Boolean = false,
) {
    val now = nowState.value
    val main = now.format(DateTimeFormatter.ofPattern(if (clock24h) "HH:mm" else "h:mm", Locale.US))
    val ampm = if (clock24h) "" else now.format(DateTimeFormatter.ofPattern(" a", Locale.US))
    val gregorian = now.format(DateTimeFormatter.ofPattern("EEE, MMM d, yyyy", Locale.US))
    if (large) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f).padding(end = 10.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Header(name, logoUrl, online, muted, nameSize = 27.sp, logoHeight = 44.dp)
                FitText(gregorian, TextStyle(color = MasjidColors.Strong, fontWeight = FontWeight.Medium), 24f)
                if (hijri.isNotBlank()) {
                    val weight = if (isSpecial(hijri)) FontWeight.Bold else FontWeight.Medium
                    FitText(hijriLine(hijri), TextStyle(color = MasjidColors.Gold, fontWeight = weight), 24f)
                }
            }
            Row(verticalAlignment = Alignment.Bottom) {
                // "12:02" needs a little less than "5:12" to leave room for the dates.
                val size = if (main.length < 5) 74.sp else 70.sp
                Text(main, color = MasjidColors.Strong, fontSize = size, fontWeight = FontWeight.Bold, lineHeight = size)
                if (ampm.isNotEmpty()) {
                    Text(
                        ampm,
                        color = MasjidColors.Strong,
                        fontSize = 22.sp,
                        fontWeight = FontWeight.Medium,
                        modifier = Modifier.padding(bottom = 10.dp),
                    )
                }
            }
        }
        return
    }
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Header(name, logoUrl, online, muted)
            Text(gregorian, color = MasjidColors.Cream, fontSize = 18.sp, maxLines = 1)
            if (hijri.isNotBlank()) {
                Text(
                    hijriLine(hijri),
                    color = MasjidColors.Gold,
                    fontSize = 18.sp,
                    fontWeight = if (isSpecial(hijri)) FontWeight.Bold else FontWeight.Normal,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
        Row(verticalAlignment = Alignment.Bottom) {
            Text(main, color = MasjidColors.Strong, fontSize = 64.sp, fontWeight = FontWeight.Bold, lineHeight = 66.sp)
            if (ampm.isNotEmpty()) {
                Text(ampm, color = MasjidColors.TextDim, fontSize = 22.sp, modifier = Modifier.padding(bottom = 10.dp))
            }
        }
    }
}

@Composable
private fun ClockAndDates(
    nowState: State<ZonedDateTime>,
    hijri: String,
    clock24h: Boolean,
) {
    val now = nowState.value
    val main = now.format(DateTimeFormatter.ofPattern(if (clock24h) "HH:mm" else "h:mm", Locale.US))
    val seconds = now.format(DateTimeFormatter.ofPattern(":ss", Locale.US))
    val ampm = if (clock24h) "" else now.format(DateTimeFormatter.ofPattern(" a", Locale.US))
    val gregorian = now.format(DateTimeFormatter.ofPattern("EEEE, MMMM d, yyyy", Locale.US))
    Column {
        Row(verticalAlignment = Alignment.Bottom) {
            Text(main, color = MasjidColors.Strong, fontSize = 56.sp, fontWeight = FontWeight.Bold, lineHeight = 58.sp)
            Text(seconds, color = MasjidColors.TextDim, fontSize = 26.sp, modifier = Modifier.padding(bottom = 8.dp))
            if (ampm.isNotEmpty()) {
                Text(ampm, color = MasjidColors.TextDim, fontSize = 20.sp, modifier = Modifier.padding(bottom = 9.dp))
            }
        }
        Text(gregorian, color = MasjidColors.Cream, fontSize = 15.sp)
        if (hijri.isNotBlank()) {
            Text(
                hijriLine(hijri),
                color = MasjidColors.Gold,
                fontSize = if (isSpecial(hijri)) 17.sp else 15.sp,
                fontWeight = if (isSpecial(hijri)) FontWeight.Bold else FontWeight.Normal,
            )
        }
    }
}

@Composable
private fun CountdownCard(
    payload: SyncPayload?,
    nowState: State<ZonedDateTime>,
    fontSize: TextUnit = 22.sp,
) {
    val now = nowState.value
    // Ramadan countdowns first, then the next Iqamah (the everyday countdown).
    val countdown =
        PrayerCalculator.ramadanCountdown(payload, now)
            ?: PrayerCalculator.iqamahCountdown(payload, now)
            ?: PrayerCalculator.countdown(payload, now)
            ?: return
    val iftar = countdown.event.key == "iftar" || PrayerCalculator.bigIqamahCountdown(payload, now) != null
    Box(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(14.dp))
            .background(if (iftar) MasjidColors.Gold else MasjidColors.Chip)
            .padding(horizontal = 16.dp, vertical = 8.dp),
    ) {
        Text(
            countdown.text,
            color = if (iftar) MasjidColors.OnAccent else MasjidColors.OnChip,
            fontSize = fontSize,
            fontWeight = FontWeight.SemiBold,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

/** "11:47 AM" with a smaller "AM", so big times fit side by side. */
private fun timeWithSmallSuffix(text: String): AnnotatedString {
    val space = text.lastIndexOf(' ')
    if (space < 0 || !(text.endsWith("AM") || text.endsWith("PM"))) return AnnotatedString(text)
    return buildAnnotatedString {
        append(text.substring(0, space))
        withStyle(SpanStyle(fontSize = 0.55.em)) { append(" " + text.substring(space + 1)) }
    }
}

/** Last minutes before Iqamah: gold block, "DHUHR IQAMAH IN", a huge m:ss and the admin's message. */
@Composable
private fun BigIqamahCountdown(
    modifier: Modifier,
    countdown: Countdown,
    payload: SyncPayload?,
    timeSize: TextUnit,
) {
    val label = if (countdown.event.key == "jumuah") countdown.event.name else "${countdown.event.name} Iqamah"
    val message = payload?.masjid?.iqamahCountdownMessage.orEmpty()
    Column(
        modifier
            .clip(RoundedCornerShape(18.dp))
            .background(Brush.verticalGradient(listOf(MasjidColors.Gold, MasjidColors.GoldDeep)))
            .padding(horizontal = 16.dp, vertical = 12.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Text(
            "${label.uppercase(Locale.US)} IN",
            color = MasjidColors.OnAccent,
            fontSize = (timeSize.value * 0.13f).coerceAtLeast(14f).sp,
            fontWeight = FontWeight.Bold,
            letterSpacing = 3.sp,
            maxLines = 1,
        )
        Text(
            PrayerCalculator.formatMinSec(countdown.remaining),
            color = MasjidColors.OnAccent,
            fontSize = timeSize,
            fontWeight = FontWeight.ExtraBold,
            lineHeight = timeSize,
            maxLines = 1,
        )
        if (message.isNotBlank()) {
            Text(
                message,
                color = MasjidColors.OnAccent,
                fontSize = (timeSize.value * 0.14f).coerceAtLeast(15f).sp,
                fontWeight = FontWeight.SemiBold,
                textAlign = TextAlign.Center,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}

@Composable
private fun PrayerTable(
    day: DaySchedule,
    highlight: String?,
    clock24h: Boolean,
    modifier: Modifier,
    caption: String? = null,
    textScale: Float = 1f,
    /** Portrait: header labels grow with the table, the "TOMORROW" caption gets its own line, next prayer row 5% bigger. */
    bigHeader: Boolean = false,
) {
    val rowSize = (21 * textScale).sp
    val headerSize = if (bigHeader) (9 * textScale).sp else 11.sp
    // 1.05x is the most that still fits "11:51 AM" at 1.8x.
    val activeSize = if (bigHeader) (21 * 1.05f * textScale).sp else rowSize
    // Large tables: about equal columns, so "Maghrib" and "Sunrise" are not clipped at 1.8x
    // (portrait 446 dp row: name ~154 dp for a ~140 dp word, times ~146 dp for ~135 dp).
    val nameWeight = if (textScale >= 1.6f) 1.05f else 1.2f
    val timeWeight = 1f
    Column(
        modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(14.dp))
            .background(MasjidColors.Panel)
            .padding(horizontal = 10.dp, vertical = 6.dp),
    ) {
        if (bigHeader && caption != null) {
            Text(
                caption,
                color = MasjidColors.Amber,
                fontSize = headerSize,
                fontWeight = FontWeight.Bold,
                letterSpacing = 1.5.sp,
                maxLines = 1,
                softWrap = false,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.fillMaxWidth().padding(start = 10.dp, end = 10.dp, top = 4.dp),
            )
        }
        Row(Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 2.dp)) {
            val captionInHeader = caption != null && !bigHeader
            HeaderCell(if (captionInHeader) caption.orEmpty() else "PRAYER", Modifier.weight(nameWeight), TextAlign.Start, captionInHeader, headerSize, bigHeader)
            HeaderCell("ADHAN", Modifier.weight(timeWeight), TextAlign.End, fontSize = headerSize, bold = bigHeader)
            HeaderCell("IQAMAH", Modifier.weight(timeWeight), TextAlign.End, fontSize = headerSize, bold = bigHeader)
        }
        val rows =
            buildList {
                day.ramadan?.imsak?.let { add(PrayerTime("imsak", "Imsak", it, null)) }
                addAll(day.prayers)
                day.ramadan?.taraweeh?.let { add(PrayerTime("taraweeh", "Taraweeh", "", it)) }
            }
        for (p in rows) {
            val active = highlight == p.key
            val extra = p.key == "imsak" || p.key == "taraweeh"
            val isFridayDhuhr = p.key == "dhuhr" && day.dhuhrReplacedByJumuah
            Row(
                Modifier
                    .weight(1f)
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(10.dp))
                    .then(
                        if (active) {
                            Modifier.background(MasjidColors.GoldSoft).border(2.dp, MasjidColors.Gold, RoundedCornerShape(10.dp))
                        } else {
                            Modifier
                        },
                    ).padding(horizontal = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                val color = if (active) MasjidColors.Strong else MasjidColors.Cream
                val weight = if (active) FontWeight.Bold else FontWeight.Medium
                val size = if (active) activeSize else rowSize
                Text(
                    p.name,
                    color = if (active || extra) MasjidColors.Gold else color,
                    fontSize = size,
                    fontWeight = weight,
                    maxLines = 1,
                    softWrap = false,
                    modifier = Modifier.weight(nameWeight),
                )
                Text(
                    if (p.adhan.isBlank()) AnnotatedString("") else timeWithSmallSuffix(PrayerCalculator.displayTime(p.adhan, clock24h)),
                    color = color,
                    fontSize = size,
                    fontWeight = weight,
                    maxLines = 1,
                    softWrap = false,
                    textAlign = TextAlign.End,
                    modifier = Modifier.weight(timeWeight),
                )
                Text(
                    when {
                        p.key == "sunrise" || p.key == "imsak" -> ""
                        isFridayDhuhr -> "Jumu'ah"
                        else -> PrayerCalculator.displayTime(p.iqamah, clock24h)
                    }.let { timeWithSmallSuffix(it) },
                    color = if (isFridayDhuhr) MasjidColors.TextDim else color,
                    fontSize = if (isFridayDhuhr) (16 * textScale).sp else size,
                    fontWeight = FontWeight.Bold,
                    maxLines = 1,
                    softWrap = false,
                    textAlign = TextAlign.End,
                    modifier = Modifier.weight(timeWeight),
                )
            }
        }
    }
}

@Composable
private fun HeaderCell(
    text: String,
    modifier: Modifier,
    align: TextAlign,
    highlightText: Boolean = false,
    fontSize: TextUnit = 11.sp,
    bold: Boolean = false,
) {
    Text(
        text,
        color = if (highlightText) MasjidColors.Amber else MasjidColors.TextDim,
        fontSize = fontSize,
        fontWeight = if (bold) FontWeight.Bold else FontWeight.SemiBold,
        letterSpacing = 1.5.sp,
        textAlign = align,
        modifier = modifier,
    )
}

@Composable
private fun JumuahBar(
    shifts: List<JumuahShift>,
    active: Boolean,
    clock24h: Boolean,
    textScale: Float = 1f,
) {
    Row(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(if (active) MasjidColors.GoldSoft else MasjidColors.Panel)
            .then(if (active) Modifier.border(2.dp, MasjidColors.Gold, RoundedCornerShape(12.dp)) else Modifier)
            .padding(horizontal = 16.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            "JUMU'AH",
            color = MasjidColors.Gold,
            fontSize = (15 * textScale).sp,
            fontWeight = FontWeight.Bold,
            modifier = Modifier.width((92 * textScale).dp),
        )
        // One time per shift: the khutbah start. Labels show only when there are several shifts.
        shifts.forEachIndexed { i, s ->
            if (i > 0) Spacer(Modifier.width(22.dp))
            Column {
                Text(
                    PrayerCalculator.displayTime(s.khutbah, clock24h),
                    color = MasjidColors.Strong,
                    fontSize = (21 * textScale).sp,
                    fontWeight = FontWeight.Bold,
                )
                if (shifts.size > 1) {
                    Text(s.label, color = MasjidColors.TextDim, fontSize = 11.sp)
                }
            }
        }
    }
}

// ------------------------------------------------- extra-large times (portrait)

/** One line that shrinks (to 3/4 at most) before it is cut off, e.g. "Ramadan Mubarak · Day 12 of 30". */
@Composable
private fun FitText(
    text: String,
    style: TextStyle,
    size: Float,
    modifier: Modifier = Modifier,
) {
    BoxWithConstraints(modifier.fillMaxWidth()) {
        val measurer = rememberTextMeasurer()
        val density = LocalDensity.current
        val base = LocalTextStyle.current.merge(style)
        val width = constraints.maxWidth
        val scale =
            remember(text, width, density, base, size) {
                linesFitScale(measurer, density, text, width, 1) { base.copy(fontSize = (size * it).sp) }
            }
        Text(text, style = base.copy(fontSize = (size * scale).sp), maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

/** "Isha Iqamah in" on the left, a larger "1h 47m" on the right. */
@Composable
private fun LargeCountdownCard(
    payload: SyncPayload?,
    nowState: State<ZonedDateTime>,
) {
    val now = nowState.value
    val countdown =
        PrayerCalculator.ramadanCountdown(payload, now)
            ?: PrayerCalculator.iqamahCountdown(payload, now)
            ?: PrayerCalculator.countdown(payload, now)
            ?: return
    val iftar = countdown.event.key == "iftar"
    val color = if (iftar) MasjidColors.OnAccent else MasjidColors.OnChip
    Row(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(14.dp))
            .background(if (iftar) MasjidColors.Gold else MasjidColors.Chip)
            .padding(horizontal = 16.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        FitText(
            PrayerCalculator.countdownLabel(countdown),
            TextStyle(color = color, fontWeight = FontWeight.Bold),
            32f,
            Modifier.weight(1f).padding(end = 10.dp),
        )
        Text(
            PrayerCalculator.formatDuration(countdown.remaining),
            color = color,
            fontSize = 44.sp,
            fontWeight = FontWeight.Bold,
            maxLines = 1,
            softWrap = false,
        )
    }
}

private const val LARGE_IQAMAH_SP = 58f
private const val LARGE_TEXT_SP = 46f

/** 1 when a row is tall enough for [LARGE_IQAMAH_SP], less when QR codes, the countdown or Ramadan rows squeeze it. */
internal fun largeTableScale(rowHeightDp: Float): Float = (rowHeightDp / (LARGE_IQAMAH_SP * 1.25f)).coerceIn(0.4f, 1f)

/** "4:33 PM" as "4:33". */
internal fun withoutAmPm(time: String): String = time.removeSuffix(" AM").removeSuffix(" PM")

/**
 * Portrait table with the largest text the 540 dp width allows: Iqamah is the biggest time, AM/PM is
 * left out, thin lines separate the rows, and a single Jumu'ah takes over the Dhuhr row on Fridays.
 */
@Composable
private fun LargePrayerTable(
    day: DaySchedule,
    highlight: String?,
    clock24h: Boolean,
    modifier: Modifier,
    caption: String?,
) {
    // At 46/46/58 sp these fit "Maghrib", "10:58" and "10:48" side by side.
    val nameWeight = 1.12f
    val adhanWeight = 0.9f
    val iqamahWeight = 1.06f
    val jumuah = PrayerCalculator.jumuahInTable(day)
    val rows =
        buildList {
            day.ramadan?.imsak?.let { add(PrayerTime("imsak", "Imsak", it, null)) }
            addAll(day.prayers)
            day.ramadan?.taraweeh?.let { add(PrayerTime("taraweeh", "Taraweeh", "", it)) }
        }
    if (rows.isEmpty()) return

    fun isActive(p: PrayerTime) = highlight == p.key || (highlight == "jumuah" && p.key == "dhuhr" && jumuah != null)

    fun time(value: String?) = withoutAmPm(PrayerCalculator.displayTime(value, clock24h))

    Column(
        modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(14.dp))
            .background(MasjidColors.Panel)
            .padding(horizontal = 8.dp, vertical = 6.dp),
    ) {
        if (caption != null) {
            Text(
                caption,
                color = MasjidColors.Amber,
                fontSize = 24.sp,
                fontWeight = FontWeight.Bold,
                letterSpacing = 1.sp,
                maxLines = 1,
                softWrap = false,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.fillMaxWidth().padding(start = 8.dp, end = 8.dp, top = 4.dp),
            )
        }
        Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 2.dp)) {
            LargeHeaderCell("PRAYER", Modifier.weight(nameWeight), TextAlign.Start, MasjidColors.Cream)
            LargeHeaderCell("ADHAN", Modifier.weight(adhanWeight), TextAlign.End, MasjidColors.Cream)
            LargeHeaderCell("IQAMAH", Modifier.weight(iqamahWeight), TextAlign.End, MasjidColors.Gold)
        }
        BoxWithConstraints(Modifier.weight(1f).fillMaxWidth()) {
            val scale = largeTableScale(maxHeight.value / rows.size)
            val textSize = (LARGE_TEXT_SP * scale).sp
            val iqamahSize = (LARGE_IQAMAH_SP * scale).sp
            Column(Modifier.fillMaxSize()) {
                rows.forEachIndexed { i, p ->
                    val active = isActive(p)
                    val extra = p.key == "imsak" || p.key == "taraweeh"
                    val friday = p.key == "dhuhr" && day.dhuhrReplacedByJumuah
                    // No line next to the highlighted row, which has its own border.
                    if (i > 0 && !active && !isActive(rows[i - 1])) {
                        Box(Modifier.fillMaxWidth().height(1.dp).background(MasjidColors.TextDim.copy(alpha = 0.25f)))
                    }
                    Row(
                        Modifier
                            .weight(1f)
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(10.dp))
                            .then(
                                if (active) {
                                    Modifier.background(MasjidColors.GoldSoft).border(3.dp, MasjidColors.Gold, RoundedCornerShape(10.dp))
                                } else {
                                    Modifier
                                },
                            ).padding(horizontal = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        val noAdhan = p.adhan.isBlank()
                        Text(
                            if (friday && jumuah != null) "Jumu'ah" else p.name,
                            color = if (active || extra) MasjidColors.Gold else MasjidColors.Strong,
                            fontSize = textSize,
                            fontWeight = if (active) FontWeight.Bold else FontWeight.Medium,
                            maxLines = 1,
                            softWrap = false,
                            // "Taraweeh" is the longest name and has no Adhan: it takes that space too.
                            modifier = Modifier.weight(if (noAdhan) nameWeight + adhanWeight else nameWeight),
                        )
                        if (!noAdhan) {
                            Text(
                                time(p.adhan),
                                color = MasjidColors.Strong,
                                fontSize = textSize,
                                fontWeight = FontWeight.Medium,
                                maxLines = 1,
                                softWrap = false,
                                textAlign = TextAlign.End,
                                modifier = Modifier.weight(adhanWeight),
                            )
                        }
                        Text(
                            when {
                                p.key == "sunrise" || p.key == "imsak" -> ""
                                friday && jumuah != null -> time(jumuah.khutbah)
                                friday -> "Jumu'ah"
                                else -> time(p.iqamah)
                            },
                            color = MasjidColors.Strong,
                            // Several Jumu'ah shifts: the word points to the bar below the table.
                            fontSize = if (friday && jumuah == null) (34 * scale).sp else iqamahSize,
                            fontWeight = FontWeight.Bold,
                            maxLines = 1,
                            softWrap = false,
                            textAlign = TextAlign.End,
                            modifier = Modifier.weight(iqamahWeight),
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun LargeHeaderCell(
    text: String,
    modifier: Modifier,
    align: TextAlign,
    color: Color,
) {
    Text(
        text,
        color = color,
        fontSize = 20.sp,
        fontWeight = FontWeight.Bold,
        letterSpacing = 1.sp,
        maxLines = 1,
        softWrap = false,
        textAlign = align,
        modifier = modifier,
    )
}

/** Jumu'ah under the large table: one big time, or up to several smaller ones with their labels. */
@Composable
private fun LargeJumuahBar(
    shifts: List<JumuahShift>,
    active: Boolean,
    clock24h: Boolean,
) {
    val timeSize =
        when (shifts.size) {
            1 -> 46.sp
            2 -> 34.sp
            else -> 24.sp
        }
    Row(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(if (active) MasjidColors.GoldSoft else MasjidColors.Panel)
            .then(if (active) Modifier.border(3.dp, MasjidColors.Gold, RoundedCornerShape(12.dp)) else Modifier)
            .padding(horizontal = 16.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            "Jumu'ah",
            color = MasjidColors.Gold,
            fontSize = if (shifts.size == 1) 36.sp else 30.sp,
            fontWeight = FontWeight.Bold,
            maxLines = 1,
            softWrap = false,
            modifier = Modifier.weight(1f),
        )
        shifts.forEachIndexed { i, s ->
            if (i > 0) Spacer(Modifier.width(18.dp))
            Column(horizontalAlignment = Alignment.End) {
                Text(
                    timeWithSmallSuffix(PrayerCalculator.displayTime(s.khutbah, clock24h)),
                    color = MasjidColors.Strong,
                    fontSize = timeSize,
                    fontWeight = FontWeight.Bold,
                    maxLines = 1,
                    softWrap = false,
                )
                if (shifts.size > 1) Text(s.label, color = MasjidColors.Cream, fontSize = 16.sp, maxLines = 1)
            }
        }
    }
}

/** Newest text announcement on screens with flyers off: gold label, title, then the text. */
@Composable
private fun AnnouncementBox(
    flyer: Flyer,
    maxLines: Int,
) {
    Column(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(MasjidColors.Panel)
            .border(1.dp, MasjidColors.Gold.copy(alpha = 0.6f), RoundedCornerShape(12.dp))
            .padding(horizontal = 14.dp, vertical = 8.dp),
    ) {
        Text("ANNOUNCEMENT", color = MasjidColors.Gold, fontSize = 11.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.5.sp)
        // Longer titles and texts shrink a little (to about 3/4 size) before they are cut off.
        BoxWithConstraints(Modifier.fillMaxWidth()) {
            val measurer = rememberTextMeasurer()
            val density = LocalDensity.current
            val base = LocalTextStyle.current
            val width = constraints.maxWidth
            val body = flyer.text.orEmpty()
            val titleScale =
                remember(flyer.title, width, density, base) {
                    linesFitScale(measurer, density, flyer.title, width, 1) { announcementTitleStyle(base, it) }
                }
            val bodyScale =
                remember(body, width, maxLines, density, base) {
                    linesFitScale(measurer, density, body, width, maxLines) { announcementBodyStyle(base, it) }
                }
            Column {
                Text(flyer.title, style = announcementTitleStyle(base, titleScale), maxLines = 1, overflow = TextOverflow.Ellipsis)
                if (body.isNotBlank()) {
                    Text(body, style = announcementBodyStyle(base, bodyScale), maxLines = maxLines, overflow = TextOverflow.Ellipsis)
                }
            }
        }
    }
}

private fun announcementTitleStyle(
    base: TextStyle,
    scale: Float,
) = base.merge(TextStyle(color = MasjidColors.Strong, fontSize = 18.sp * scale, fontWeight = FontWeight.Bold))

private fun announcementBodyStyle(
    base: TextStyle,
    scale: Float,
) = base.merge(TextStyle(color = MasjidColors.Cream, fontSize = 15.sp * scale, lineHeight = 19.sp * scale))

/** Largest scale between 0.75 and 1 at which [text] fits in [maxLines] lines of [width] px (0.75 if it never does). */
private fun linesFitScale(
    measurer: TextMeasurer,
    density: Density,
    text: String,
    width: Int,
    maxLines: Int,
    style: (Float) -> TextStyle,
): Float {
    if (text.isBlank() || width <= 0 || width == Constraints.Infinity) return 1f

    fun fits(scale: Float): Boolean {
        val r = measurer.measure(text, style(scale), constraints = Constraints(maxWidth = width), density = density)
        return r.lineCount <= maxLines && !r.didOverflowWidth
    }
    if (fits(1f)) return 1f
    var lo = 0.75f
    var hi = 1f
    repeat(6) {
        val mid = (lo + hi) / 2
        if (fits(mid)) lo = mid else hi = mid
    }
    return lo
}

@Composable
private fun UpcomingChangeBox(
    changes: List<IqamahChange>,
    clock24h: Boolean = false,
    maxLines: Int = 1,
) {
    var index by remember(changes) { mutableIntStateOf(0) }
    if (changes.size > 1) {
        LaunchedEffect(changes, index) {
            delay(8000)
            index = (index + 1) % changes.size
        }
    }
    val change = changes[index % changes.size]
    Row(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(MasjidColors.AmberBg)
            .border(1.5.dp, MasjidColors.Amber, RoundedCornerShape(12.dp))
            .padding(horizontal = 14.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            "IQAMAH CHANGE",
            color = MasjidColors.Amber,
            fontSize = 11.sp,
            fontWeight = FontWeight.Bold,
            letterSpacing = 1.sp,
            modifier = Modifier.width(96.dp),
        )
        Text(
            alertText(change, clock24h),
            color = MasjidColors.Strong,
            fontSize = 14.sp,
            fontWeight = FontWeight.SemiBold,
            maxLines = maxLines,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.weight(1f),
        )
    }
}

// ------------------------------------------------------------------ right side

@Composable
private fun FlyerSlideshow(
    flyers: List<Flyer>,
    welcomeTitle: String,
    welcomeText: String,
    logoUrl: String?,
    changes: List<IqamahChange> = emptyList(),
    clock24h: Boolean = false,
    compact: Boolean = false,
    payload: SyncPayload? = null,
) {
    // Built-in slides: the welcome card when there are no flyers, and a "Prayer time
    // changes" slide whenever a change is coming up.
    val slides =
        buildList {
            addAll(flyers)
            if (flyers.isEmpty()) add(Flyer(id = WELCOME_SLIDE_ID, kind = "welcome", slideSeconds = 12))
            if (changes.isNotEmpty()) add(Flyer(id = CHANGES_SLIDE_ID, kind = "changes", slideSeconds = 15))
        }
    val ids = slides.map { it.id }
    var index by remember(ids) { mutableIntStateOf(0) }
    val current = slides[index % slides.size]
    if (slides.size > 1) {
        LaunchedEffect(ids, index) {
            delay(current.slideSeconds.coerceAtLeast(3) * 1000L)
            index = (index + 1) % slides.size
        }
    }
    Crossfade(targetState = current, animationSpec = tween(900), label = "flyer") { flyer ->
        SlideContent(flyer, welcomeTitle, welcomeText, logoUrl, changes, clock24h, compact, payload)
    }
}

@Composable
private fun SlideContent(
    flyer: Flyer,
    welcomeTitle: String,
    welcomeText: String,
    logoUrl: String?,
    changes: List<IqamahChange>,
    clock24h: Boolean,
    compact: Boolean,
    payload: SyncPayload? = null,
    /** Portrait full-screen slide: short text flyers grow to fill it. */
    growText: Boolean = false,
) {
    val maxScale = if (growText) TEXT_FLYER_MAX_GROW else 1f
    if (flyer.kind == "ramadan_week") {
        RamadanWeekSlide(payload, clock24h, compact)
    } else if (flyer.kind == "eid") {
        EidSlide(payload, clock24h, compact)
    } else if (flyer.kind == "welcome") {
        WelcomeCard(welcomeTitle, welcomeText, logoUrl)
    } else if (flyer.kind == "changes") {
        ChangesSlide(changes, clock24h, compact)
    } else if (flyer.kind == "image" && !flyer.imageUrl.isNullOrBlank()) {
        SubcomposeAsyncImage(
            model = ImageRequest.Builder(LocalContext.current).data(flyer.imageUrl).build(),
            contentDescription = flyer.title,
            contentScale = ContentScale.Fit,
            modifier = Modifier.fillMaxSize(),
            error = { TextFlyer(flyer.title, flyer.text ?: "", maxScale) },
        )
    } else {
        TextFlyer(flyer.title, flyer.text ?: "", maxScale)
    }
}

/**
 * Portrait with flyers on: the whole screen takes turns. The prayer-times page shows for the
 * screen's "times_page_seconds" (admin setting, default [PORTRAIT_TIMES_SECONDS]), then each flyer (and the "Prayer time changes" slide) full screen
 * for its own duration, with a slim clock + countdown bar. Within 10 minutes of the next
 * Adhan/Iqamah the prayer-times page stays up.
 */
@Composable
private fun PortraitRotation(
    outer: Modifier,
    timesOuter: Modifier,
    payload: SyncPayload?,
    nowState: State<ZonedDateTime>,
    day: DaySchedule?,
    table: Pair<DaySchedule, Boolean>?,
    highlight: String?,
    changes: List<IqamahChange>,
    flyers: List<Flyer>,
    clock24h: Boolean,
    online: Boolean,
    muted: Boolean,
) {
    val slides =
        buildList {
            addAll(flyers)
            if (changes.isNotEmpty()) add(Flyer(id = CHANGES_SLIDE_ID, kind = "changes", slideSeconds = 15))
        }
    val ids = slides.map { it.id }
    // -1 = prayer-times page, 0..n-1 = slides.
    var page by remember(ids) { mutableIntStateOf(-1) }
    val countdown = PrayerCalculator.countdown(payload, nowState.value)
    val holdMinutes = maxOf(PORTRAIT_HOLD_MINUTES, (payload?.masjid?.iqamahCountdownMinutes ?: 0).toLong())
    val prayerSoon = countdown != null && countdown.remaining.toMinutes() < holdMinutes
    val showing = if (prayerSoon || slides.isEmpty()) -1 else page.coerceIn(-1, slides.size - 1)
    if (slides.isNotEmpty() && !prayerSoon) {
        LaunchedEffect(ids, page) {
            val timesSeconds = (payload?.screen?.timesPageSeconds ?: PORTRAIT_TIMES_SECONDS).coerceIn(10, 600)
            val seconds = if (page < 0) timesSeconds else slides[page].slideSeconds.coerceAtLeast(5)
            delay(seconds * 1000L)
            page = if (page + 1 >= slides.size) -1 else page + 1
        }
    }
    Crossfade(targetState = showing, animationSpec = tween(900), label = "portraitPage") { p ->
        if (p < 0) {
            TimesOnlyLayout(timesOuter, true, payload, nowState, day, table, highlight, changes, clock24h, online, muted)
        } else {
            Column(outer, verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Box(
                    Modifier
                        .weight(1f)
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(18.dp))
                        .background(MasjidColors.Panel),
                ) {
                    SlideContent(
                        slides[p],
                        payload?.masjid?.welcomeTitle.orEmpty(),
                        payload?.masjid?.welcomeText.orEmpty(),
                        payload?.masjid.themedLogo(),
                        changes,
                        clock24h,
                        compact = false,
                        payload = payload,
                        growText = true,
                    )
                }
                SlimClockBar(nowState, payload, clock24h)
            }
        }
    }
}

/** Bottom bar on full-screen flyer pages: clock on the left, next prayer countdown on the right. */
@Composable
private fun SlimClockBar(
    nowState: State<ZonedDateTime>,
    payload: SyncPayload?,
    clock24h: Boolean,
) {
    val now = nowState.value
    val time = now.format(DateTimeFormatter.ofPattern(if (clock24h) "HH:mm" else "h:mm a", Locale.US))
    val countdown = PrayerCalculator.iqamahCountdown(payload, now) ?: PrayerCalculator.countdown(payload, now)
    Row(
        Modifier
            .fillMaxWidth()
            .height(64.dp)
            .clip(RoundedCornerShape(14.dp))
            .background(MasjidColors.Chip)
            .padding(horizontal = 18.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(time, color = MasjidColors.OnChip, fontSize = 30.sp, fontWeight = FontWeight.Bold, maxLines = 1)
        Spacer(Modifier.width(16.dp))
        Text(
            countdown?.text.orEmpty(),
            color = MasjidColors.OnChip,
            fontSize = 22.sp,
            fontWeight = FontWeight.SemiBold,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            textAlign = TextAlign.End,
            modifier = Modifier.weight(1f),
        )
    }
}

/** Ramadan timetable: the next 7 days of Imsak (suhoor ends) and Iftar (Maghrib). */
@Composable
private fun RamadanWeekSlide(
    payload: SyncPayload?,
    clock24h: Boolean,
    compact: Boolean,
) {
    val zone = PrayerCalculator.zoneOf(payload)
    val today = ZonedDateTime.now(zone).toLocalDate()
    val rows = PrayerCalculator.ramadanWeek(payload, today, if (compact) 5 else 7)
    val numbers = rows.associate { (d, _, _) -> d to PrayerCalculator.dayFor(payload, d)?.ramadan?.day }
    val rowSize = if (compact) 18.sp else 24.sp
    Column(
        Modifier
            .fillMaxSize()
            .padding(horizontal = if (compact) 16.dp else 32.dp, vertical = if (compact) 10.dp else 22.dp),
        verticalArrangement = Arrangement.Center,
    ) {
        Text("RAMADAN TIMETABLE", color = MasjidColors.Gold, fontSize = 15.sp, fontWeight = FontWeight.Bold, letterSpacing = 2.sp)
        Spacer(Modifier.height(if (compact) 6.dp else 12.dp))
        Row(Modifier.fillMaxWidth().padding(vertical = 4.dp)) {
            HeaderCell("DAY", Modifier.weight(1.4f), TextAlign.Start)
            HeaderCell("SUHOOR ENDS", Modifier.weight(1f), TextAlign.End)
            HeaderCell("IFTAR", Modifier.weight(1f), TextAlign.End)
        }
        rows.forEachIndexed { i, (d, imsak, iftar) ->
            val isToday = i == 0
            Row(
                Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(8.dp))
                    .then(if (isToday) Modifier.background(MasjidColors.GoldSoft) else Modifier)
                    .padding(vertical = if (compact) 3.dp else 6.dp, horizontal = 6.dp),
            ) {
                val n = numbers[d]?.let { "$it · " }.orEmpty()
                val label = n + d.format(DateTimeFormatter.ofPattern("EEE, MMM d", Locale.US))
                val color = if (isToday) MasjidColors.Strong else MasjidColors.Cream
                Text(label, color = color, fontSize = rowSize, maxLines = 1, softWrap = false, modifier = Modifier.weight(1.4f))
                Text(
                    PrayerCalculator.displayTime(imsak, clock24h),
                    color = color,
                    fontSize = rowSize,
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 1,
                    softWrap = false,
                    textAlign = TextAlign.End,
                    modifier = Modifier.weight(1f),
                )
                Text(
                    PrayerCalculator.displayTime(iftar, clock24h),
                    color = MasjidColors.Gold,
                    fontSize = rowSize,
                    fontWeight = FontWeight.Bold,
                    maxLines = 1,
                    softWrap = false,
                    textAlign = TextAlign.End,
                    modifier = Modifier.weight(1f),
                )
            }
        }
    }
}

/** Eid prayer time(s), shown from Ramadan day 27 through Eid day. */
@Composable
private fun EidSlide(
    payload: SyncPayload?,
    clock24h: Boolean,
    compact: Boolean,
) {
    val info = payload?.ramadan
    val date =
        info
            ?.eidDate
            ?.let { runCatching { java.time.LocalDate.parse(it) }.getOrNull() }
            ?.format(DateTimeFormatter.ofPattern("EEEE, MMMM d", Locale.US))
    Column(
        Modifier
            .fillMaxSize()
            .padding(if (compact) 16.dp else 32.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text("EID AL-FITR PRAYER", color = MasjidColors.Gold, fontSize = 16.sp, fontWeight = FontWeight.Bold, letterSpacing = 2.sp)
        Spacer(Modifier.height(10.dp))
        Text("Eid Mubarak", color = MasjidColors.Strong, fontSize = if (compact) 30.sp else 44.sp, fontWeight = FontWeight.Bold)
        if (date != null) {
            Spacer(Modifier.height(6.dp))
            Text(date + " (expected)", color = MasjidColors.Cream, fontSize = if (compact) 16.sp else 22.sp)
        }
        Spacer(Modifier.height(if (compact) 10.dp else 18.dp))
        val times = info?.eidTimes.orEmpty()
        times.forEachIndexed { i, t ->
            val label = if (times.size > 1) "${ordinal(i + 1)} prayer  " else "Prayer  "
            Row(verticalAlignment = Alignment.Bottom) {
                Text(label, color = MasjidColors.TextDim, fontSize = if (compact) 16.sp else 22.sp)
                Text(
                    PrayerCalculator.displayTime(t, clock24h),
                    color = MasjidColors.Gold,
                    fontSize = if (compact) 30.sp else 40.sp,
                    fontWeight = FontWeight.Bold,
                )
            }
        }
    }
}

private fun ordinal(n: Int) =
    when (n) {
        1 -> "1st"
        2 -> "2nd"
        3 -> "3rd"
        else -> "${n}th"
    }

/**
 * Title and text of a text flyer. Short flyers keep the normal size; longer ones shrink
 * (title, text, gaps and padding together) until the whole message fits the slide.
 * With [maxScale] above 1 (portrait full screen) short flyers also grow, up to [maxScale],
 * until they fill [TEXT_FLYER_GROW_FILL] of the slide's height.
 */
@Composable
private fun TextFlyer(
    title: String,
    text: String,
    maxScale: Float = 1f,
) {
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val measurer = rememberTextMeasurer()
        val density = LocalDensity.current
        val base = LocalTextStyle.current
        val boxW = constraints.maxWidth
        val boxH = constraints.maxHeight
        val scale =
            remember(title, text, boxW, boxH, density, base) {
                textFlyerScale(measurer, density, base, title, text, boxW, boxH, maxScale)
            }
        val titleStyle = textFlyerTitleStyle(base, scale)
        val bodyStyle = textFlyerBodyStyle(base, scale)
        Column(
            Modifier
                .fillMaxSize()
                .padding(textFlyerPadding(scale, maxScale)),
            verticalArrangement = Arrangement.Center,
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text(title, style = titleStyle, overflow = TextOverflow.Ellipsis)
            if (text.isNotBlank()) {
                Spacer(Modifier.height(textFlyerGap(scale)))
                Text(text, style = bodyStyle, overflow = TextOverflow.Ellipsis)
            }
        }
    }
}

private const val TEXT_FLYER_MIN_SCALE = 0.3f

/** Portrait: short flyers grow up to this (beyond it short messages break into one or two words a line). */
private const val TEXT_FLYER_MAX_GROW = 2.4f

/** Growing stops when the text fills this share of the slide's height, so it never touches the edges. */
private const val TEXT_FLYER_GROW_FILL = 0.88f

private fun textFlyerTitleStyle(
    base: TextStyle,
    scale: Float,
) = base.merge(
    TextStyle(
        color = MasjidColors.Gold,
        fontSize = 38.sp * scale,
        lineHeight = 44.sp * scale,
        fontWeight = FontWeight.Bold,
        textAlign = TextAlign.Center,
    ),
)

private fun textFlyerBodyStyle(
    base: TextStyle,
    scale: Float,
) = base.merge(
    TextStyle(
        color = MasjidColors.Cream,
        fontSize = 26.sp * scale,
        lineHeight = 34.sp * scale,
        textAlign = TextAlign.Center,
    ),
)

private fun textFlyerPadding(
    scale: Float,
    maxScale: Float = 1f,
): Dp {
    val pad = (40.dp * scale).coerceAtLeast(14.dp)
    return if (maxScale > 1f) pad.coerceAtMost(32.dp) else pad
}

private fun textFlyerGap(scale: Float): Dp = 18.dp * scale.coerceAtMost(2f)

/** Largest scale (at most 1, the normal size) at which the title and text fit a [boxW] x [boxH] px slide. */
private fun textFlyerScale(
    measurer: TextMeasurer,
    density: Density,
    base: TextStyle,
    title: String,
    text: String,
    boxW: Int,
    boxH: Int,
    maxScale: Float = 1f,
): Float {
    if (boxW <= 0 || boxH <= 0 || boxW == Constraints.Infinity || boxH == Constraints.Infinity) return 1f

    // Grown text must not break inside a word: the longest word of the title and of the text fits a line.
    fun wordsFit(
        scale: Float,
        width: Int,
    ): Boolean {
        fun longest(s: String) = s.split(Regex("\\s+")).maxByOrNull { it.length }.orEmpty()
        val titleWord = measurer.measure(longest(title), textFlyerTitleStyle(base, scale), density = density).size.width
        val textWord = if (text.isBlank()) 0 else measurer.measure(longest(text), textFlyerBodyStyle(base, scale), density = density).size.width
        return titleWord <= width && textWord <= width
    }

    fun fits(
        scale: Float,
        fill: Float = 1f,
    ): Boolean {
        val pad = with(density) { textFlyerPadding(scale, maxScale).roundToPx() }
        val width = (boxW - 2 * pad).coerceAtLeast(1)
        val room = boxH - 2 * pad
        var used =
            measurer.measure(title, textFlyerTitleStyle(base, scale), constraints = Constraints(maxWidth = width), density = density).size.height
        if (text.isNotBlank()) {
            used += with(density) { textFlyerGap(scale).roundToPx() }
            used +=
                measurer.measure(text, textFlyerBodyStyle(base, scale), constraints = Constraints(maxWidth = width), density = density).size.height
        }
        if (scale > 1f && !wordsFit(scale, width)) return false
        return used <= room * fill
    }
    if (fits(1f)) {
        if (maxScale <= 1f) return 1f
        if (!fits(1f, TEXT_FLYER_GROW_FILL)) return 1f
        if (fits(maxScale, TEXT_FLYER_GROW_FILL)) return maxScale
        var lo = 1f
        var hi = maxScale
        repeat(12) {
            val mid = (lo + hi) / 2
            if (fits(mid, TEXT_FLYER_GROW_FILL)) lo = mid else hi = mid
        }
        return lo
    }
    var lo = TEXT_FLYER_MIN_SCALE
    var hi = 1f
    repeat(10) {
        val mid = (lo + hi) / 2
        if (fits(mid)) lo = mid else hi = mid
    }
    return lo
}

@Composable
private fun WelcomeCard(
    title: String,
    text: String,
    logoUrl: String?,
) {
    Column(
        Modifier
            .fillMaxSize()
            .padding(40.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        if (!logoUrl.isNullOrBlank()) {
            AsyncImage(
                model = logoUrl,
                contentDescription = null,
                contentScale = ContentScale.Fit,
                modifier = Modifier.height(170.dp),
            )
            Spacer(Modifier.height(18.dp))
        } else {
            Text("بِسْمِ ٱللَّٰهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ", color = MasjidColors.Gold, fontSize = 30.sp, textAlign = TextAlign.Center)
            Spacer(Modifier.height(24.dp))
        }
        Text(
            title.ifBlank { "Welcome" },
            color = MasjidColors.Strong,
            fontSize = 36.sp,
            fontWeight = FontWeight.Bold,
            textAlign = TextAlign.Center,
        )
        if (text.isNotBlank()) {
            Spacer(Modifier.height(16.dp))
            Text(text, color = MasjidColors.Cream, fontSize = 22.sp, textAlign = TextAlign.Center, lineHeight = 30.sp)
        }
    }
}

private const val WELCOME_SLIDE_ID = -1
private const val PORTRAIT_TIMES_SECONDS = 30
private const val PORTRAIT_HOLD_MINUTES = 10L
private const val CHANGES_SLIDE_ID = -2

/** Short one-line alert text, e.g. "Isha 7:15 PM · from Sun, Dec 13", so it fits beside the label. */
private fun alertText(
    c: IqamahChange,
    clock24h: Boolean,
): String {
    val day = shortDate(c.date)
    if (c.kind == "adhan") return "Clocks change $day · Adhan times shift 1 hour"
    if (c.newIqamah.isBlank()) return c.message
    val name = c.prayerName.ifBlank { c.prayer }
    val time = PrayerCalculator.displayTime(c.newIqamah, clock24h)
    return if (c.singleDay) "$name $time · $day only" else "$name $time · from $day"
}

private fun shortDate(iso: String): String =
    runCatching {
        LocalDate.parse(iso).format(DateTimeFormatter.ofPattern("EEE, MMM d", Locale.US))
    }.getOrDefault(iso)

/** Full-panel slide listing upcoming prayer time changes, old → new. */
@Composable
private fun ChangesSlide(
    changes: List<IqamahChange>,
    clock24h: Boolean,
    compact: Boolean = false,
) {
    Column(
        Modifier
            .fillMaxSize()
            .padding(horizontal = if (compact) 16.dp else 32.dp, vertical = if (compact) 10.dp else 24.dp),
        verticalArrangement = Arrangement.Center,
    ) {
        Text(
            "PRAYER TIME CHANGES",
            color = MasjidColors.Amber,
            fontSize = 15.sp,
            fontWeight = FontWeight.Bold,
            letterSpacing = 2.sp,
        )
        if (!compact) {
            Spacer(Modifier.height(4.dp))
            Text("Coming up", color = MasjidColors.Strong, fontSize = 30.sp, fontWeight = FontWeight.Bold)
        }
        Spacer(Modifier.height(if (compact) 6.dp else 16.dp))
        for (c in changes.take(if (compact) 3 else 5)) {
            Row(
                Modifier
                    .fillMaxWidth()
                    .padding(vertical = 5.dp)
                    .clip(RoundedCornerShape(10.dp))
                    .background(MasjidColors.Panel)
                    .padding(horizontal = 16.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(Modifier.weight(1f)) {
                    Text(
                        (if (c.singleDay) "" else "From ") + shortDate(c.date) + if (c.singleDay) " only" else "",
                        color = MasjidColors.TextDim,
                        fontSize = 13.sp,
                    )
                    Text(
                        if (c.kind == "adhan") "Clocks change" else c.prayerName.ifBlank { c.prayer } + " Iqamah",
                        color = MasjidColors.Strong,
                        fontSize = 21.sp,
                        fontWeight = FontWeight.Bold,
                    )
                }
                if (c.kind == "adhan") {
                    Text(
                        c.message.substringAfter(": ", c.message).replaceFirstChar { it.uppercase() },
                        color = MasjidColors.Cream,
                        fontSize = 15.sp,
                        textAlign = TextAlign.End,
                        modifier = Modifier.weight(1.3f),
                    )
                } else {
                    if (c.oldIqamah.isNotBlank()) {
                        Text(
                            PrayerCalculator.displayTime(c.oldIqamah, clock24h),
                            color = MasjidColors.TextDim,
                            fontSize = 19.sp,
                            textDecoration = TextDecoration.LineThrough,
                        )
                        Text("  →  ", color = MasjidColors.TextDim, fontSize = 19.sp)
                    }
                    Text(
                        PrayerCalculator.displayTime(c.newIqamah, clock24h),
                        color = MasjidColors.Gold,
                        fontSize = 24.sp,
                        fontWeight = FontWeight.Bold,
                    )
                }
            }
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun TickerBox(
    text: String,
    modifier: Modifier,
) {
    Box(
        modifier
            .fillMaxHeight()
            .clip(RoundedCornerShape(14.dp))
            .background(MasjidColors.Panel)
            .padding(horizontal = 18.dp),
        contentAlignment = Alignment.CenterStart,
    ) {
        if (text.isNotBlank()) {
            Text(
                text,
                color = MasjidColors.Strong,
                fontSize = 20.sp,
                maxLines = 1,
                modifier = Modifier.basicMarquee(iterations = Int.MAX_VALUE),
            )
        }
    }
}
