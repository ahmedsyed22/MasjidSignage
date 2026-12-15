package com.masjid.signage.data

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

object PairingCheck {
    /** Error messages the signage backend sends when this TV's pairing is no longer valid. */
    private val UNPAIR_ERRORS = setOf("unknown screen code", "invalid api key")

    /**
     * True only when our own backend says the pairing is gone (its JSON error on a 401/404).
     * Any other 401/404, such as an HTML error page while PythonAnywhere or the web app is
     * being reloaded, is a temporary failure: the TV keeps its pairing and tries again.
     */
    fun isUnpairResponse(
        code: Int,
        body: String,
    ): Boolean {
        if (code != 401 && code != 404) return false
        val error =
            runCatching {
                Json.parseToJsonElement(body).jsonObject["error"]?.jsonPrimitive?.content
            }.getOrNull() ?: return false
        return error.trim().lowercase() in UNPAIR_ERRORS
    }
}
