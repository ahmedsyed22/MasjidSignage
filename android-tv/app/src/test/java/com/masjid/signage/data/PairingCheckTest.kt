package com.masjid.signage.data

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PairingCheckTest {
    @Test
    fun unknownScreenCodeFromOurServerUnpairs() {
        assertTrue(PairingCheck.isUnpairResponse(404, """{"error": "unknown screen code"}"""))
    }

    @Test
    fun invalidApiKeyFromOurServerUnpairs() {
        assertTrue(PairingCheck.isUnpairResponse(401, """{"error":"invalid API key"}"""))
    }

    @Test
    fun htmlNotFoundPageKeepsPairing() {
        val html = "<!DOCTYPE html><html><body><h1>Not Found</h1></body></html>"
        assertFalse(PairingCheck.isUnpairResponse(404, html))
    }

    @Test
    fun emptyUnauthorizedKeepsPairing() {
        assertFalse(PairingCheck.isUnpairResponse(401, ""))
    }

    @Test
    fun otherJsonErrorKeepsPairing() {
        assertFalse(PairingCheck.isUnpairResponse(404, """{"error": "no such route"}"""))
        assertFalse(PairingCheck.isUnpairResponse(404, """{"detail": "unknown screen code"}"""))
    }

    @Test
    fun ourMessageWithAnotherStatusKeepsPairing() {
        assertFalse(PairingCheck.isUnpairResponse(500, """{"error": "unknown screen code"}"""))
        assertFalse(PairingCheck.isUnpairResponse(200, """{"error": "invalid API key"}"""))
    }
}
