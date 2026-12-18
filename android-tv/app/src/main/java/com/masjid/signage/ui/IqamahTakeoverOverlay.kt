package com.masjid.signage.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.tv.material3.Text
import coil.compose.AsyncImage
import com.masjid.signage.TakeoverState
import com.masjid.signage.ui.theme.MasjidColors
import kotlinx.coroutines.flow.StateFlow
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale

/** Full-screen "Prayer in progress – silence your phones" overlay shown at Iqamah time. */
@Composable
fun IqamahTakeoverOverlay(
    state: TakeoverState,
    now: StateFlow<ZonedDateTime>,
    message: String,
    clock24h: Boolean,
    logoUrl: String? = null,
    portrait: Boolean = false,
) {
    val current = now.collectAsStateWithLifecycle().value
    val elapsed = (current.toInstant().toEpochMilli() - state.startedAtMillis).coerceAtLeast(0)
    val remaining = (state.durationMillis - elapsed).coerceAtLeast(0)
    val fraction = if (state.durationMillis > 0) remaining.toFloat() / state.durationMillis else 0f
    val clock = current.format(DateTimeFormatter.ofPattern(if (clock24h) "HH:mm" else "h:mm a", Locale.US))

    Box(
        Modifier
            .fillMaxSize()
            .background(
                Brush.radialGradient(
                    listOf(MasjidColors.BgTop, MasjidColors.BgBottom, MasjidColors.BgDeepest),
                ),
            ),
        contentAlignment = Alignment.Center,
    ) {
        Column(
            Modifier.padding(horizontal = if (portrait) 32.dp else 64.dp, vertical = 36.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
        ) {
            if (!logoUrl.isNullOrBlank()) {
                AsyncImage(model = logoUrl, contentDescription = null, modifier = Modifier.height(72.dp))
                Spacer(Modifier.height(18.dp))
            }
            Text(
                state.title,
                color = MasjidColors.Gold,
                fontSize = if (portrait) 40.sp else 54.sp,
                fontWeight = FontWeight.Bold,
                letterSpacing = if (portrait) 2.sp else 4.sp,
                textAlign = TextAlign.Center,
            )
            Spacer(Modifier.height(26.dp))
            SilentPhoneIcon(Modifier.size(120.dp))
            Spacer(Modifier.height(24.dp))
            Text(
                message,
                color = MasjidColors.Strong,
                fontSize = if (portrait) 28.sp else 32.sp,
                fontWeight = FontWeight.SemiBold,
                textAlign = TextAlign.Center,
                lineHeight = if (portrait) 36.sp else 40.sp,
            )
            Spacer(Modifier.height(30.dp))
            Text(clock, color = MasjidColors.Cream, fontSize = 64.sp, fontWeight = FontWeight.Light)
            Spacer(Modifier.height(22.dp))
            Box(
                Modifier
                    .fillMaxWidth(if (portrait) 0.75f else 0.45f)
                    .height(8.dp)
                    .clip(RoundedCornerShape(4.dp))
                    .background(if (MasjidColors.IsDark) Color(0x33FFFFFF) else Color(0x220A241B)),
            ) {
                Box(
                    Modifier
                        .fillMaxHeight()
                        .fillMaxWidth(fraction)
                        .background(MasjidColors.Gold),
                )
            }
            Spacer(Modifier.height(10.dp))
            val mins = remaining / 60_000
            val secs = (remaining / 1000) % 60
            Text(
                String.format(Locale.US, "Returning to the schedule in %d:%02d  ·  Press BACK to close", mins, secs),
                color = MasjidColors.TextDim,
                fontSize = 14.sp,
                textAlign = TextAlign.Center,
            )
        }
    }
}

/** A phone outline with a red "no" sign across it, drawn in code (no icon library needed). */
@Composable
private fun SilentPhoneIcon(modifier: Modifier) {
    Canvas(modifier) {
        val w = size.width
        val h = size.height
        val stroke = w * 0.055f
        val phoneW = w * 0.40f
        val phoneH = h * 0.70f
        val left = (w - phoneW) / 2
        val top = (h - phoneH) / 2
        drawRoundRect(
            color = MasjidColors.Strong,
            topLeft = Offset(left, top),
            size = Size(phoneW, phoneH),
            cornerRadius = CornerRadius(w * 0.06f),
            style = Stroke(width = stroke),
        )
        drawLine(
            MasjidColors.Strong,
            Offset(left + phoneW * 0.35f, top + phoneH * 0.10f),
            Offset(left + phoneW * 0.65f, top + phoneH * 0.10f),
            strokeWidth = stroke * 0.7f,
            cap = StrokeCap.Round,
        )
        drawCircle(MasjidColors.Strong, radius = stroke * 0.75f, center = Offset(w / 2, top + phoneH * 0.88f))
        val red = Color(0xFFE53935)
        drawCircle(red, radius = w * 0.47f, center = Offset(w / 2, h / 2), style = Stroke(width = stroke * 1.3f))
        drawLine(
            red,
            Offset(w * 0.17f, h * 0.17f),
            Offset(w * 0.83f, h * 0.83f),
            strokeWidth = stroke * 1.3f,
            cap = StrokeCap.Round,
        )
    }
}
