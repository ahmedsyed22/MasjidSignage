package com.masjid.signage.ui.theme

import androidx.compose.runtime.Composable
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.tv.material3.MaterialTheme
import androidx.tv.material3.darkColorScheme
import androidx.tv.material3.lightColorScheme
import com.masjid.signage.data.ThemeInfo

/** The colours of one TV theme. Roles match `backend/utils/themes.py`. */
@Immutable
data class MasjidPalette(
    val bgTop: Color,
    val bgMiddle: Color,
    val bgBottom: Color,
    val bgDeepest: Color,
    val chip: Color,
    val onChip: Color,
    val accent: Color,
    val accentDeep: Color,
    val accentSoft: Color,
    val onAccent: Color,
    val text: Color,
    val textStrong: Color,
    val textDim: Color,
    val warning: Color,
    val warningSoft: Color,
    val danger: Color,
    val panel: Color,
    val qrLabel: Color,
    val dark: Boolean = true,
) {
    companion object {
        /** Emerald & Gold: the original look, used until the server sends a theme. */
        val Emerald =
            MasjidPalette(
                bgTop = Color(0xFF0B4A36),
                bgMiddle = Color(0xFF062E22),
                bgBottom = Color(0xFF041F17),
                bgDeepest = Color(0xFF020F0B),
                chip = Color(0xFF146C50),
                onChip = Color(0xFFFFFFFF),
                accent = Color(0xFFE6C36A),
                accentDeep = Color(0xFFC9A14A),
                accentSoft = Color(0x40E6C36A),
                onAccent = Color(0xFF041F17),
                text = Color(0xFFF6F1E3),
                textStrong = Color(0xFFFFFFFF),
                textDim = Color(0xFFB9D3C8),
                warning = Color(0xFFFFB74D),
                warningSoft = Color(0x33FFB74D),
                danger = Color(0xFFEF7B7B),
                panel = Color(0x26000000),
                qrLabel = Color(0xFF041F17),
            )

        /** Palette for the server's theme; any colour that is missing or unreadable keeps its Emerald value. */
        fun from(theme: ThemeInfo?): MasjidPalette {
            if (theme == null || theme.colors.isEmpty()) return Emerald
            val c = theme.colors
            fun pick(role: String, fallback: Color): Color = parseArgb(c[role])?.let { Color(it.toInt()) } ?: fallback
            val e = Emerald
            return MasjidPalette(
                bgTop = pick("bg_top", e.bgTop),
                bgMiddle = pick("bg_middle", e.bgMiddle),
                bgBottom = pick("bg_bottom", e.bgBottom),
                bgDeepest = pick("bg_deepest", e.bgDeepest),
                chip = pick("chip", e.chip),
                onChip = pick("on_chip", e.onChip),
                accent = pick("accent", e.accent),
                accentDeep = pick("accent_deep", e.accentDeep),
                accentSoft = pick("accent_soft", e.accentSoft),
                onAccent = pick("on_accent", e.onAccent),
                text = pick("text", e.text),
                textStrong = pick("text_strong", e.textStrong),
                textDim = pick("text_dim", e.textDim),
                warning = pick("warning", e.warning),
                warningSoft = pick("warning_soft", e.warningSoft),
                danger = pick("danger", e.danger),
                panel = pick("panel", e.panel),
                qrLabel = pick("qr_label", e.qrLabel),
                dark = theme.dark,
            )
        }

        /** "#RRGGBB" or "#AARRGGBB" (alpha first) to an ARGB value, or null if it is not one of those. */
        fun parseArgb(hex: String?): Long? {
            val v = hex?.trim()?.removePrefix("#") ?: return null
            if (v.length != 6 && v.length != 8) return null
            if (!v.all { it.isDigit() || it.lowercaseChar() in 'a'..'f' }) return null
            val n = v.toLong(16)
            return if (v.length == 6) 0xFF000000L or n else n
        }
    }
}

/**
 * The current theme's colours. Reading them inside a composable subscribes to theme changes,
 * so the screen repaints when a sync brings a new theme.
 */
object MasjidColors {
    private val current = mutableStateOf(MasjidPalette.Emerald)

    val palette: MasjidPalette get() = current.value

    fun apply(palette: MasjidPalette) {
        if (current.value != palette) current.value = palette
    }

    val Gold get() = palette.accent
    val GoldDeep get() = palette.accentDeep
    val GoldSoft get() = palette.accentSoft
    val OnAccent get() = palette.onAccent
    val Cream get() = palette.text
    val Strong get() = palette.textStrong
    val TextDim get() = palette.textDim
    val Amber get() = palette.warning
    val AmberBg get() = palette.warningSoft
    val Danger get() = palette.danger
    val Panel get() = palette.panel
    val Chip get() = palette.chip
    val OnChip get() = palette.onChip
    val QrLabel get() = palette.qrLabel
    val BgTop get() = palette.bgTop
    val BgMiddle get() = palette.bgMiddle
    val BgBottom get() = palette.bgBottom
    val BgDeepest get() = palette.bgDeepest
    val IsDark get() = palette.dark

    val Background get() = Brush.verticalGradient(listOf(palette.bgTop, palette.bgMiddle, palette.bgBottom))
}

@Composable
fun MasjidTheme(content: @Composable () -> Unit) {
    val p = MasjidColors.palette
    MaterialTheme(
        colorScheme =
            if (p.dark) {
                darkColorScheme(
                    primary = p.accent,
                    onPrimary = p.onAccent,
                    secondary = p.chip,
                    onSecondary = p.onChip,
                    background = p.bgMiddle,
                    onBackground = p.text,
                    surface = p.bgTop,
                    onSurface = p.text,
                )
            } else {
                lightColorScheme(
                    primary = p.accent,
                    onPrimary = p.onAccent,
                    secondary = p.chip,
                    onSecondary = p.onChip,
                    background = p.bgMiddle,
                    onBackground = p.text,
                    surface = p.bgTop,
                    onSurface = p.text,
                )
            },
        content = content,
    )
}

/** Logo for the current theme: the white version on dark themes, the normal one on light themes. */
fun com.masjid.signage.data.MasjidInfo?.themedLogo(): String? =
    if (MasjidColors.IsDark) this?.logoOnDarkUrl else this?.logoUrl
