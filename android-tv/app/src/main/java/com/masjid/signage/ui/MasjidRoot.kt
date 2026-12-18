package com.masjid.signage.ui

import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.tv.material3.Text
import com.masjid.signage.MainViewModel
import com.masjid.signage.TakeoverState
import com.masjid.signage.ui.theme.MasjidColors
import com.masjid.signage.ui.theme.MasjidPalette
import com.masjid.signage.ui.theme.themedLogo

@Composable
fun MasjidRoot(vm: MainViewModel) {
    val config by vm.config.collectAsStateWithLifecycle()
    val payload by vm.payload.collectAsStateWithLifecycle()
    val takeover by vm.takeover.collectAsStateWithLifecycle()
    val menuOpen by vm.menuOpen.collectAsStateWithLifecycle()
    val status by vm.syncStatus.collectAsStateWithLifecycle()
    val message by vm.message.collectAsStateWithLifecycle()
    val pairing by vm.pairing.collectAsStateWithLifecycle()
    val palette = remember(payload?.theme) { MasjidPalette.from(payload?.theme) }
    SideEffect { MasjidColors.apply(palette) }

    Box(Modifier.fillMaxSize().background(MasjidColors.Background)) {
        val cfg = config
        when {
            cfg == null -> Unit // DataStore still loading (a few milliseconds)
            !cfg.isPaired ->
                PairingScreen(
                    initialServer = cfg.serverUrl,
                    initialScreenCode = cfg.screenCode,
                    state = pairing,
                    lastError = status.lastError,
                    onPair = vm::pair,
                )
            else -> {
                val rotation = ScreenOrientation.contentRotation(payload?.screen?.orientation)
                val portrait = rotation != 0f
                // Signage and takeover are drawn rotated for TVs mounted on their side.
                // The settings menu stays unrotated so the remote's arrow keys match what moves.
                Box(
                    Modifier
                        .fillMaxSize()
                        .quarterTurn(rotation)
                        .background(MasjidColors.Background),
                ) {
                    MasjidSignageScreen(
                        payload = payload,
                        now = vm.now,
                        clock24h = cfg.clock24h,
                        online = status.isOnline(),
                        muted = cfg.localMute,
                        portrait = portrait,
                    )

                    // Keep the last takeover visible while it fades out.
                    var lastTakeover by remember { mutableStateOf<TakeoverState?>(null) }
                    if (takeover != null) lastTakeover = takeover
                    AnimatedVisibility(
                        visible = takeover != null,
                        enter = fadeIn(tween(900)),
                        exit = fadeOut(tween(900)),
                    ) {
                        lastTakeover?.let { t ->
                            IqamahTakeoverOverlay(
                                state = t,
                                now = vm.now,
                                message =
                                    payload?.masjid?.takeoverMessage
                                        ?: "Please Silence Your Phones & Straighten the Rows",
                                logoUrl = payload?.masjid.themedLogo(),
                                clock24h = cfg.clock24h,
                                portrait = portrait,
                            )
                        }
                    }
                }

                if (menuOpen) {
                    SettingsMenuOverlay(
                        config = cfg,
                        payload = payload,
                        status = status,
                        onForceSync = vm::forceSync,
                        onTestAudio = vm::testAdhanAudio,
                        onStopAudio = vm::stopAudio,
                        onPreviewTakeover = vm::previewTakeover,
                        onToggleMute = vm::toggleLocalMute,
                        onToggleClock = vm::toggleClock24h,
                        onChangeScreen = vm::changeScreenCode,
                        onClose = vm::closeMenu,
                        updateStatus = vm.updateStatus(),
                        updateAvailable = vm.updateAvailable(),
                        onInstallUpdate = vm::installUpdateNow,
                    )
                }
            }
        }

        // Kiosk behaviour: Back closes overlays but never leaves the app (use Home for that).
        BackHandler(enabled = true) {
            when {
                menuOpen -> vm.closeMenu()
                takeover != null -> vm.dismissTakeover()
            }
        }

        message?.let { text ->
            Box(
                Modifier
                    .align(Alignment.BottomCenter)
                    .padding(bottom = 48.dp)
                    .clip(RoundedCornerShape(24.dp))
                    .background(Color(0xE6000000))
                    .padding(horizontal = 24.dp, vertical = 12.dp),
            ) {
                Text(text, color = Color.White, fontSize = 16.sp)
            }
        }
    }
}
