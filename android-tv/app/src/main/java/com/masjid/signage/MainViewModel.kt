package com.masjid.signage

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.masjid.signage.audio.PrayerAudioPlayer
import com.masjid.signage.audio.PrayerSound
import com.masjid.signage.data.DeviceConfig
import com.masjid.signage.data.DeviceSettings
import com.masjid.signage.data.SyncOutcome
import com.masjid.signage.data.SyncPayload
import com.masjid.signage.data.SyncRepository
import com.masjid.signage.data.SyncStatus
import com.masjid.signage.domain.EventType
import com.masjid.signage.domain.PrayerCalculator
import com.masjid.signage.domain.PrayerEvent
import com.masjid.signage.update.AppUpdater
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.filterNotNull
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import java.time.ZonedDateTime

data class TakeoverState(
    val title: String,
    val prayerKey: String,
    val startedAtMillis: Long,
    val durationMillis: Long,
)

data class PairingUiState(
    val busy: Boolean = false,
    val error: String? = null,
)

class MainViewModel(
    app: Application,
) : AndroidViewModel(app) {
    private val settings = DeviceSettings(app)
    private val repo = SyncRepository(app, settings)
    private val audio = PrayerAudioPlayer(app)
    private val updater = AppUpdater(app)

    val config: StateFlow<DeviceConfig?> =
        settings.config.stateIn(viewModelScope, SharingStarted.Eagerly, null)
    val payload: StateFlow<SyncPayload?> = repo.payload
    val syncStatus: StateFlow<SyncStatus> = repo.status

    private val _now = MutableStateFlow(ZonedDateTime.now())
    val now: StateFlow<ZonedDateTime> = _now.asStateFlow()

    private val _takeover = MutableStateFlow<TakeoverState?>(null)
    val takeover: StateFlow<TakeoverState?> = _takeover.asStateFlow()

    private val _menuOpen = MutableStateFlow(false)
    val menuOpen: StateFlow<Boolean> = _menuOpen.asStateFlow()

    private val _message = MutableStateFlow<String?>(null)
    val message: StateFlow<String?> = _message.asStateFlow()

    private val _pairing = MutableStateFlow(PairingUiState())
    val pairing: StateFlow<PairingUiState> = _pairing.asStateFlow()

    // Conflated so a Force sync pressed during a running sync still triggers one more sync.
    private val syncRequests = Channel<Unit>(Channel.CONFLATED)
    private val fired = mutableSetOf<String>()
    private var ready = false
    private var messageJob: Job? = null

    init {
        viewModelScope.launch {
            repo.loadCached()
            fired += settings.firedEvents()
            ready = true
        }
        viewModelScope.launch { runClock() }
        viewModelScope.launch { runSyncLoop() }
    }

    // ------------------------------------------------------------ clock & triggers

    private suspend fun runClock() {
        while (viewModelScope.isActive) {
            val zone = PrayerCalculator.zoneOf(payload.value)
            val current = ZonedDateTime.now(zone)
            _now.value = current
            onTick(current)
            delay(1000L - System.currentTimeMillis() % 1000L)
        }
    }

    private fun onTick(now: ZonedDateTime) {
        _takeover.value?.let {
            if (System.currentTimeMillis() >= it.startedAtMillis + it.durationMillis) _takeover.value = null
        }
        if (!ready) return
        val p = payload.value ?: return
        val due = PrayerCalculator.dueEvents(p, now, fired)
        if (due.isEmpty()) return
        val keep = setOf(now.toLocalDate().toString(), now.toLocalDate().minusDays(1).toString())
        for (event in due) {
            fired += event.id
            viewModelScope.launch { settings.markFired(event.id, keep) }
            handleEvent(event, p)
        }
    }

    private fun handleEvent(
        event: PrayerEvent,
        p: SyncPayload,
    ) {
        val muted = config.value?.localMute == true
        val screen = p.screen
        when (event.type) {
            EventType.ADHAN ->
                if (!muted) {
                    when (screen.adhanAudioMode) {
                        "chime" ->
                            audio.play(
                                PrayerSound.ADHAN_CHIME,
                                screen.volumePercent,
                                repo.audioFileFor(p.audio.adhanChimeUrl),
                            )
                        "full_adhan" ->
                            audio.play(
                                PrayerSound.ADHAN_FULL,
                                screen.volumePercent,
                                repo.audioFileFor(p.audio.adhanFullUrl),
                            )
                    }
                }
            EventType.IQAMAH -> {
                if (screen.enableIqamahTakeover) startTakeover(event, p)
                if (!muted && screen.iqamahAudioMode == "chime") {
                    audio.play(
                        PrayerSound.IQAMAH_CHIME,
                        screen.volumePercent,
                        repo.audioFileFor(p.audio.iqamahChimeUrl),
                    )
                }
            }
            EventType.SUNRISE -> Unit
        }
    }

    private fun startTakeover(
        event: PrayerEvent,
        p: SyncPayload,
    ) {
        _menuOpen.value = false
        _takeover.value =
            TakeoverState(
                title = "${event.name.uppercase()} IQAMAH",
                prayerKey = event.key,
                startedAtMillis = System.currentTimeMillis(),
                durationMillis = PrayerCalculator.takeoverMinutes(p, event) * 60_000L,
            )
    }

    // ------------------------------------------------------------------- syncing

    @OptIn(ExperimentalCoroutinesApi::class)
    private suspend fun runSyncLoop() {
        config
            .filterNotNull()
            // Only pairing details restart the loop; mute/clock toggles do not.
            .map { it.copy(localMute = false, clock24h = false) }
            .distinctUntilChanged()
            .collectLatest { cfg ->
                if (!cfg.isPaired) return@collectLatest
                while (true) {
                    val outcome = repo.sync(cfg)
                    if (outcome is SyncOutcome.Unpaired) return@collectLatest
                    if (outcome is SyncOutcome.Success) updater.maybeUpdateOvernight(outcome.payload.appUpdate)
                    withTimeoutOrNull(SYNC_INTERVAL_MS) { syncRequests.receive() }
                }
            }
    }

    /** One line for the TV menu, e.g. "v1.3.0 installs tonight (1-3 AM)". */
    fun updateStatus(): String = updater.status(payload.value?.appUpdate)

    fun updateAvailable(): Boolean = updater.isNewer(payload.value?.appUpdate)

    /** "Install update" in the TV menu: installs right away (may show Android's confirm screen). */
    fun installUpdateNow() {
        val update = payload.value?.appUpdate ?: return
        if (!updater.isNewer(update)) return
        toast("Downloading v${update.versionName}… the screen restarts when done")
        viewModelScope.launch {
            if (!updater.install(update)) toast("Update failed: ${updater.status(update)}")
        }
    }

    fun forceSync() {
        syncRequests.trySend(Unit)
        toast("Syncing with the server…")
    }

    fun pair(
        serverUrl: String,
        screenCode: String,
        pin: String,
    ) {
        if (_pairing.value.busy) return
        if (serverUrl.isBlank() || serverUrl.contains("<username>")) {
            _pairing.value = PairingUiState(error = "Enter your PythonAnywhere address, e.g. https://yourname.pythonanywhere.com")
            return
        }
        if (screenCode.isBlank() || pin.isBlank()) {
            _pairing.value = PairingUiState(error = "Enter the screen code and the 6-digit PIN.")
            return
        }
        _pairing.value = PairingUiState(busy = true)
        viewModelScope.launch {
            repo
                .pair(serverUrl, screenCode, pin)
                .onSuccess {
                    _pairing.value = PairingUiState()
                    toast("Paired as ${it.screenName.ifBlank { it.screenCode }}")
                }.onFailure { _pairing.value = PairingUiState(error = it.message ?: "Pairing failed") }
        }
    }

    // ---------------------------------------------------------------- menu actions

    fun openMenu() {
        if (config.value?.isPaired == true) _menuOpen.value = true
    }

    fun closeMenu() {
        _menuOpen.value = false
    }

    fun toggleMenu() {
        if (_menuOpen.value) closeMenu() else openMenu()
    }

    fun dismissTakeover() {
        _takeover.value = null
    }

    fun testAdhanAudio() {
        val p = payload.value
        val volume = p?.screen?.volumePercent ?: 80
        if (p?.screen?.adhanAudioMode == "full_adhan") {
            audio.play(PrayerSound.ADHAN_FULL, volume, repo.audioFileFor(p.audio.adhanFullUrl))
        } else {
            audio.play(PrayerSound.ADHAN_CHIME, volume, repo.audioFileFor(p?.audio?.adhanChimeUrl))
        }
        toast(if (volume == 0) "Volume is 0% for this screen in the admin panel" else "Playing test sound")
    }

    fun stopAudio() = audio.stop()

    fun previewTakeover() {
        val p = payload.value
        val next = PrayerCalculator.nextEvent(p, now.value)
        val name = next?.takeIf { it.type != EventType.SUNRISE }?.name ?: "Asr"
        _menuOpen.value = false
        _takeover.value =
            TakeoverState(
                title = "${name.uppercase()} IQAMAH",
                prayerKey = next?.key ?: "asr",
                startedAtMillis = System.currentTimeMillis(),
                durationMillis = 60_000L,
            )
    }

    fun toggleLocalMute() {
        val muted = !(config.value?.localMute ?: false)
        viewModelScope.launch { settings.setLocalMute(muted) }
        if (muted) audio.stop()
        toast(if (muted) "Sound muted on this TV" else "Sound on")
    }

    fun toggleClock24h() {
        val enabled = !(config.value?.clock24h ?: false)
        viewModelScope.launch { settings.setClock24h(enabled) }
    }

    /** Un-pairs locally so a different screen code can be entered. */
    fun changeScreenCode() {
        _menuOpen.value = false
        viewModelScope.launch { settings.clearApiKey() }
    }

    private fun toast(text: String) {
        _message.value = text
        messageJob?.cancel()
        messageJob =
            viewModelScope.launch {
                delay(4000)
                _message.value = null
            }
    }

    override fun onCleared() {
        audio.stop()
        super.onCleared()
    }

    private companion object {
        const val SYNC_INTERVAL_MS = 5 * 60 * 1000L
    }
}
