package com.masjid.signage.data

import android.content.Context
import android.util.Log
import coil.annotation.ExperimentalCoilApi
import coil.imageLoader
import coil.request.ImageRequest
import com.masjid.signage.BuildConfig
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.withContext
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.File
import java.io.IOException
import java.net.Inet4Address
import java.net.NetworkInterface
import java.util.concurrent.TimeUnit

data class SyncStatus(
    val lastSuccessAt: Long? = null,
    val lastAttemptAt: Long? = null,
    val lastError: String? = null,
) {
    fun isOnline(nowMillis: Long = System.currentTimeMillis()): Boolean =
        lastSuccessAt != null && nowMillis - lastSuccessAt < ONLINE_WINDOW_MS

    companion object {
        const val ONLINE_WINDOW_MS = 15 * 60 * 1000L
    }
}

sealed interface SyncOutcome {
    data class Success(
        val payload: SyncPayload,
    ) : SyncOutcome

    data class Failed(
        val message: String,
    ) : SyncOutcome

    data object Unpaired : SyncOutcome
}

/**
 * Talks to the PythonAnywhere backend and keeps an offline copy of everything the TV
 * needs: the JSON payload (35 days of times), flyer images (Coil disk cache) and any
 * custom audio files.
 */
class SyncRepository(
    private val context: Context,
    private val settings: DeviceSettings,
) {
    private val json =
        Json {
            ignoreUnknownKeys = true
            explicitNulls = false
            coerceInputValues = true
        }

    private val client =
        OkHttpClient
            .Builder()
            .connectTimeout(20, TimeUnit.SECONDS)
            .readTimeout(30, TimeUnit.SECONDS)
            .callTimeout(90, TimeUnit.SECONDS)
            .build()

    private val crashLog = CrashLog(context.filesDir)
    private val payloadFile = File(context.filesDir, "sync_payload.json")
    private val audioDir = File(context.filesDir, "audio").apply { mkdirs() }

    private val _payload = MutableStateFlow<SyncPayload?>(null)
    val payload: StateFlow<SyncPayload?> = _payload.asStateFlow()

    private val _status = MutableStateFlow(SyncStatus())
    val status: StateFlow<SyncStatus> = _status.asStateFlow()

    /** Loads the last good payload from disk so the TV works immediately, even offline. */
    suspend fun loadCached() {
        withContext(Dispatchers.IO) {
            if (payloadFile.exists()) {
                runCatching { json.decodeFromString<SyncPayload>(payloadFile.readText()) }
                    .onSuccess { cached ->
                        _payload.value = cached
                        _status.update { it.copy(lastSuccessAt = payloadFile.lastModified()) }
                    }.onFailure { Log.w(TAG, "Cached payload unreadable", it) }
            }
        }
    }

    suspend fun pair(
        serverUrl: String,
        screenCode: String,
        pin: String,
    ): Result<PairResponse> =
        withContext(Dispatchers.IO) {
            runCatching {
                val base = normalizeServerUrl(serverUrl)
                val body =
                    json.encodeToString(
                        PairRequest.serializer(),
                        PairRequest(screenCode.trim().uppercase(), pin.trim()),
                    )
                val request =
                    Request
                        .Builder()
                        .url("$base/api/v1/tv/pair")
                        .post(body.toRequestBody(JSON_MEDIA))
                        .build()
                client.newCall(request).execute().use { resp ->
                    val text = resp.body?.string().orEmpty()
                    if (!resp.isSuccessful) throw IOException(pairError(resp.code, text))
                    val paired = json.decodeFromString<PairResponse>(text)
                    settings.savePairing(base, paired.screenCode, paired.apiKey)
                    paired
                }
            }
        }

    suspend fun sync(config: DeviceConfig): SyncOutcome =
        withContext(Dispatchers.IO) {
            val started = System.currentTimeMillis()
            try {
                val crash = crashLog.read()
                val heartbeat =
                    json.encodeToString(
                        Heartbeat.serializer(),
                        Heartbeat(BuildConfig.VERSION_NAME, localIpAddress(), crash?.at, crash?.text),
                    )
                val request =
                    Request
                        .Builder()
                        .url("${config.serverUrl}/api/v1/tv/${config.screenCode}/sync?days_ahead=$DAYS_AHEAD")
                        .header("X-API-Key", config.apiKey)
                        .post(heartbeat.toRequestBody(JSON_MEDIA))
                        .build()
                client.newCall(request).execute().use { resp ->
                    val text = resp.body?.string().orEmpty()
                    if (PairingCheck.isUnpairResponse(resp.code, text)) {
                        settings.clearApiKey()
                        _status.update {
                            it.copy(
                                lastAttemptAt = started,
                                lastError = "This TV was un-paired on the server (HTTP ${resp.code}). Pair it again.",
                            )
                        }
                        return@withContext SyncOutcome.Unpaired
                    }
                    if (!resp.isSuccessful) throw IOException("Server returned HTTP ${resp.code}")

                    if (crash != null) crashLog.markSent()
                    val fresh = json.decodeFromString<SyncPayload>(text)
                    if (fresh.screen.forceRefresh) clearCaches()
                    writeAtomically(payloadFile, text)
                    _payload.value = fresh
                    downloadAudio(fresh.audio)
                    prefetchImages(fresh)
                    _status.update { SyncStatus(lastSuccessAt = System.currentTimeMillis(), lastAttemptAt = started) }
                    SyncOutcome.Success(fresh)
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                Log.w(TAG, "Sync failed", e)
                val message = e.message ?: e.javaClass.simpleName
                _status.update { it.copy(lastAttemptAt = started, lastError = message) }
                SyncOutcome.Failed(message)
            }
        }

    /** Local copy of a custom MP3 for [url], or null to use the bundled sound. */
    fun audioFileFor(url: String?): File? {
        if (url.isNullOrBlank()) return null
        val file = File(audioDir, fileNameFor(url))
        return if (file.exists() && file.length() > 0) file else null
    }

    private fun downloadAudio(audio: AudioUrls) {
        val wanted = listOfNotNull(audio.adhanChimeUrl, audio.adhanFullUrl, audio.iqamahChimeUrl)
        val keep = wanted.map { fileNameFor(it) }.toSet()
        audioDir.listFiles()?.filter { it.name !in keep }?.forEach { it.delete() }
        for (url in wanted) {
            val target = File(audioDir, fileNameFor(url))
            if (target.exists() && target.length() > 0) continue
            try {
                client.newCall(Request.Builder().url(url).build()).execute().use { resp ->
                    if (!resp.isSuccessful) throw IOException("HTTP ${resp.code}")
                    val tmp = File(audioDir, "${target.name}.part")
                    resp.body?.byteStream()?.use { input -> tmp.outputStream().use { input.copyTo(it) } }
                    if (!tmp.renameTo(target)) tmp.delete()
                }
            } catch (e: Exception) {
                Log.w(TAG, "Audio download failed: $url", e)
            }
        }
    }

    private suspend fun prefetchImages(payload: SyncPayload) {
        val loader = context.imageLoader
        val urls = payload.flyers.mapNotNull { it.imageUrl } + listOfNotNull(payload.masjid.logoOnDarkUrl)
        for (url in urls) {
            loader.execute(ImageRequest.Builder(context).data(url).build())
        }
    }

    @OptIn(ExperimentalCoilApi::class)
    private fun clearCaches() {
        context.imageLoader.memoryCache?.clear()
        context.imageLoader.diskCache?.clear()
        audioDir.listFiles()?.forEach { it.delete() }
    }

    private fun writeAtomically(
        target: File,
        text: String,
    ) {
        val tmp = File(target.parentFile, "${target.name}.tmp")
        tmp.writeText(text)
        if (!tmp.renameTo(target)) {
            target.writeText(text)
            tmp.delete()
        }
    }

    private fun pairError(
        code: Int,
        body: String,
    ): String {
        val serverMessage =
            runCatching {
                json.decodeFromString<JsonObject>(body)["error"]?.jsonPrimitive?.content
            }.getOrNull()
        return when (code) {
            403 -> "Wrong PIN. Check the PIN under Screens → Manage in the admin panel."
            404 -> "Unknown screen code (or wrong server URL)."
            423 -> "Pairing is locked after too many wrong PINs. Press “New PIN” in the admin panel."
            else -> serverMessage ?: "Server returned HTTP $code"
        }
    }

    companion object {
        private const val TAG = "SyncRepository"
        private val JSON_MEDIA = "application/json; charset=utf-8".toMediaType()

        /** Days of times requested per sync, so the TV can run a month without internet. */
        const val DAYS_AHEAD = 35

        fun normalizeServerUrl(raw: String): String {
            // HTTPS only (the manifest blocks cleartext traffic; PythonAnywhere serves HTTPS).
            val url =
                raw
                    .trim()
                    .trimEnd('/')
                    .removePrefix("https://")
                    .removePrefix("http://")
            return "https://$url"
        }

        private fun fileNameFor(url: String): String =
            url.substringAfterLast('/').substringBefore('?').ifBlank { url.hashCode().toString() }

        fun localIpAddress(): String =
            runCatching {
                NetworkInterface
                    .getNetworkInterfaces()
                    .toList()
                    .filter { it.isUp && !it.isLoopback }
                    .flatMap { it.inetAddresses.toList() }
                    .firstOrNull { it is Inet4Address && !it.isLoopbackAddress }
                    ?.hostAddress
            }.getOrNull() ?: ""
    }
}
