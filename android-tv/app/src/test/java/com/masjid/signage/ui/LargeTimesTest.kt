package com.masjid.signage.ui

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class LargeTimesTest {
    @Test
    fun `tall rows use the full size and short rows shrink to fit`() {
        assertEquals(1f, largeTableScale(100f), 0f)
        for (row in listOf(70f, 55f, 40f)) assertTrue(58f * largeTableScale(row) * 1.2f <= row)
    }

    @Test
    fun `table times have no AM or PM`() {
        assertEquals("4:33", withoutAmPm("4:33 PM"))
        assertEquals("11:55", withoutAmPm("11:55 AM"))
        assertEquals("16:33", withoutAmPm("16:33"))
    }
}
