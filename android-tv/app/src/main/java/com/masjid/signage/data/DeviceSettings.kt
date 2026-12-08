package com.masjid.signage.data

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.emptyPreferences
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.core.stringSetPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import java.io.IOException

private val Context.dataStore: DataStore<Preferences> by preferencesDataStore(name = "masjid_tv")

data class DeviceConfig(
    val serverUrl: String,
    val screenCode: String,
    val apiKey: String,
    val localMute: Boolean,
    val clock24h: Boolean,
) {
    val isPaired: Boolean
        get() = serverUrl.isNotBlank() && screenCode.isNotBlank() && apiKey.isNotBlank()
}

/** Everything the TV remembers locally (survives reboots). */
class DeviceSettings(
    private val context: Context,
) {
    private object Keys {
        val SERVER = stringPreferencesKey("server_url")
        val SCREEN = stringPreferencesKey("screen_code")
        val API_KEY = stringPreferencesKey("api_key")
        val MUTE = booleanPreferencesKey("local_mute")
        val CLOCK_24H = booleanPreferencesKey("clock_24h")
        val FIRED = stringSetPreferencesKey("fired_events")
    }

    private val prefs: Flow<Preferences> =
        context.dataStore.data.catch { e ->
            if (e is IOException) emit(emptyPreferences()) else throw e
        }

    val config: Flow<DeviceConfig> =
        prefs.map { p ->
            DeviceConfig(
                serverUrl = p[Keys.SERVER] ?: DEFAULT_SERVER,
                screenCode = p[Keys.SCREEN] ?: DEFAULT_SCREEN,
                apiKey = p[Keys.API_KEY] ?: "",
                localMute = p[Keys.MUTE] ?: false,
                clock24h = p[Keys.CLOCK_24H] ?: false,
            )
        }

    suspend fun savePairing(
        serverUrl: String,
        screenCode: String,
        apiKey: String,
    ) {
        context.dataStore.edit { p ->
            p[Keys.SERVER] = serverUrl
            p[Keys.SCREEN] = screenCode
            p[Keys.API_KEY] = apiKey
        }
    }

    suspend fun clearApiKey() {
        context.dataStore.edit { it.remove(Keys.API_KEY) }
    }

    suspend fun setLocalMute(muted: Boolean) {
        context.dataStore.edit { it[Keys.MUTE] = muted }
    }

    suspend fun setClock24h(enabled: Boolean) {
        context.dataStore.edit { it[Keys.CLOCK_24H] = enabled }
    }

    suspend fun firedEvents(): Set<String> = prefs.first()[Keys.FIRED] ?: emptySet()

    /** Records a fired event id and drops ids from older days (ids start with the date). */
    suspend fun markFired(
        id: String,
        keepDatePrefixes: Set<String>,
    ) {
        context.dataStore.edit { p ->
            val kept =
                (p[Keys.FIRED] ?: emptySet()).filter { old ->
                    keepDatePrefixes.any { prefix -> old.startsWith(prefix) }
                }
            p[Keys.FIRED] = (kept + id).toSet()
        }
    }

    companion object {
        const val DEFAULT_SERVER = "https://<username>.pythonanywhere.com"
        const val DEFAULT_SCREEN = "HALL-01"
    }
}
