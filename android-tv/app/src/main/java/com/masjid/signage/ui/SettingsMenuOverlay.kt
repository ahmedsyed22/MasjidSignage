package com.masjid.signage.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.tv.material3.Button
import androidx.tv.material3.Text
import com.masjid.signage.BuildConfig
import com.masjid.signage.data.DeviceConfig
import com.masjid.signage.data.SyncPayload
import com.masjid.signage.data.SyncRepository
import com.masjid.signage.data.SyncStatus
import com.masjid.signage.ui.theme.MasjidColors

/** Hidden D-pad menu, opened with Menu or a long press of OK on the remote. */
@Composable
fun SettingsMenuOverlay(
    config: DeviceConfig,
    payload: SyncPayload?,
    status: SyncStatus,
    onForceSync: () -> Unit,
    onTestAudio: () -> Unit,
    onStopAudio: () -> Unit,
    onPreviewTakeover: () -> Unit,
    onToggleMute: () -> Unit,
    onToggleClock: () -> Unit,
    onChangeScreen: () -> Unit,
    onClose: () -> Unit,
    updateStatus: String = "",
    updateAvailable: Boolean = false,
    onInstallUpdate: () -> Unit = {},
) {
    val first = remember { FocusRequester() }
    LaunchedEffect(Unit) { runCatching { first.requestFocus() } }

    Box(Modifier.fillMaxSize().background(Color(0xCC000000)), contentAlignment = Alignment.Center) {
        Column(
            Modifier
                .width(620.dp)
                .background(MasjidColors.EmeraldDark, RoundedCornerShape(20.dp))
                .padding(28.dp),
        ) {
            Text("TV settings", color = MasjidColors.Gold, fontSize = 26.sp, fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(10.dp))
            InfoLine("Screen", "${config.screenCode}${payload?.screen?.name?.let { " · $it" } ?: ""}")
            InfoLine("Server", config.serverUrl)
            InfoLine("Last sync", lastSyncText(status))
            status.lastError?.let { InfoLine("Last error", it, MasjidColors.Danger) }
            InfoLine("App", "v${BuildConfig.VERSION_NAME} · IP ${SyncRepository.localIpAddress().ifBlank { "unknown" }}")
            if (updateStatus.isNotBlank()) InfoLine("Updates", updateStatus)
            InfoLine(
                "Audio",
                "Adhan: ${payload?.screen?.adhanAudioMode ?: "—"} · Iqamah: ${payload?.screen?.iqamahAudioMode ?: "—"} · " +
                    "Volume ${payload?.screen?.volumePercent ?: 0}%${if (config.localMute) " · MUTED on this TV" else ""}",
            )
            Spacer(Modifier.height(18.dp))

            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                MenuButton("Force sync now", onForceSync, Modifier.weight(1f).focusRequester(first))
                MenuButton("Test Adhan audio", onTestAudio, Modifier.weight(1f))
            }
            Spacer(Modifier.height(12.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                MenuButton("Preview Iqamah screen", onPreviewTakeover, Modifier.weight(1f))
                MenuButton("Stop audio", onStopAudio, Modifier.weight(1f))
            }
            Spacer(Modifier.height(12.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                MenuButton(if (config.localMute) "Unmute this TV" else "Mute this TV", onToggleMute, Modifier.weight(1f))
                MenuButton(if (config.clock24h) "Use 12-hour clock" else "Use 24-hour clock", onToggleClock, Modifier.weight(1f))
            }
            Spacer(Modifier.height(12.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                MenuButton("Change screen code", onChangeScreen, Modifier.weight(1f))
                MenuButton("Close", onClose, Modifier.weight(1f))
            }
            if (updateAvailable) {
                Spacer(Modifier.height(12.dp))
                MenuButton("Install update now", onInstallUpdate, Modifier.fillMaxWidth())
            }
        }
    }
}

@Composable
private fun MenuButton(
    label: String,
    onClick: () -> Unit,
    modifier: Modifier,
) {
    Button(onClick = onClick, modifier = modifier) {
        Text(label, fontSize = 16.sp, modifier = Modifier.fillMaxWidth())
    }
}

@Composable
private fun InfoLine(
    label: String,
    value: String,
    valueColor: Color = MasjidColors.Cream,
) {
    Row(Modifier.padding(vertical = 2.dp)) {
        Text(label, color = MasjidColors.TextDim, fontSize = 14.sp, modifier = Modifier.width(96.dp))
        Text(value, color = valueColor, fontSize = 14.sp, maxLines = 2)
    }
}

private fun lastSyncText(status: SyncStatus): String {
    val last = status.lastSuccessAt ?: return "never"
    val minutes = (System.currentTimeMillis() - last) / 60_000
    return when {
        minutes < 1 -> "just now"
        minutes < 120 -> "$minutes min ago"
        minutes < 2880 -> "${minutes / 60} h ago"
        else -> "${minutes / 1440} days ago"
    }
}
