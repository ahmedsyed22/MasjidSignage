package com.masjid.signage.ui.theme

import androidx.compose.ui.graphics.Color
import com.masjid.signage.data.ThemeInfo
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test

class MasjidPaletteTest {
    // Same values as "emerald" in backend/utils/themes.py.
    private val emeraldColors =
        mapOf(
            "bg_top" to "#0B4A36", "bg_middle" to "#062E22", "bg_bottom" to "#041F17", "bg_deepest" to "#020F0B",
            "chip" to "#146C50", "on_chip" to "#FFFFFF", "accent" to "#E6C36A", "accent_deep" to "#C9A14A",
            "accent_soft" to "#40E6C36A", "on_accent" to "#041F17", "text" to "#F6F1E3", "text_strong" to "#FFFFFF",
            "text_dim" to "#B9D3C8", "warning" to "#FFB74D", "warning_soft" to "#33FFB74D", "danger" to "#EF7B7B",
            "panel" to "#26000000", "qr_label" to "#041F17",
        )

    @Test
    fun parsesSixAndEightDigitHex() {
        assertEquals(0xFFE6C36AL, MasjidPalette.parseArgb("#E6C36A"))
        assertEquals(0x26000000L, MasjidPalette.parseArgb("#26000000"))
        assertEquals(0xFF0b5a3eL, MasjidPalette.parseArgb(" #0b5a3e "))
    }

    @Test
    fun rejectsBadHex() {
        assertNull(MasjidPalette.parseArgb(null))
        assertNull(MasjidPalette.parseArgb(""))
        assertNull(MasjidPalette.parseArgb("#FFF"))
        assertNull(MasjidPalette.parseArgb("#GG0000"))
        assertNull(MasjidPalette.parseArgb("rgba(0,0,0,.1)"))
    }

    @Test
    fun noThemeIsEmerald() {
        assertEquals(MasjidPalette.Emerald, MasjidPalette.from(null))
        assertEquals(MasjidPalette.Emerald, MasjidPalette.from(ThemeInfo()))
    }

    @Test
    fun serverEmeraldMatchesBuiltInEmerald() {
        assertEquals(MasjidPalette.Emerald, MasjidPalette.from(ThemeInfo(id = "emerald", colors = emeraldColors)))
    }

    @Test
    fun badOrMissingColoursFallBackOneByOne() {
        val p =
            MasjidPalette.from(
                ThemeInfo(id = "navy", dark = false, colors = mapOf("bg_top" to "#173A66", "accent" to "nonsense")),
            )
        assertEquals(Color(0xFF173A66), p.bgTop)
        assertEquals(MasjidPalette.Emerald.accent, p.accent)
        assertEquals(MasjidPalette.Emerald.text, p.text)
        assertFalse(p.dark)
    }
}
