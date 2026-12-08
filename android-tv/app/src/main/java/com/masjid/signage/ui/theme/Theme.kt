package com.masjid.signage.ui.theme

import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.tv.material3.MaterialTheme
import androidx.tv.material3.darkColorScheme

object MasjidColors {
    val EmeraldDeep = Color(0xFF041F17)
    val EmeraldDark = Color(0xFF062E22)
    val Emerald = Color(0xFF0B4A36)
    val EmeraldLight = Color(0xFF146C50)
    val Gold = Color(0xFFE6C36A)
    val GoldSoft = Color(0x40E6C36A)
    val Cream = Color(0xFFF6F1E3)
    val TextDim = Color(0xFFB9D3C8)
    val Amber = Color(0xFFFFB74D)
    val AmberBg = Color(0x33FFB74D)
    val Danger = Color(0xFFEF7B7B)
    val Panel = Color(0x26000000)

    val Background = Brush.verticalGradient(listOf(Emerald, EmeraldDark, EmeraldDeep))
}

@Composable
fun MasjidTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme =
            darkColorScheme(
                primary = MasjidColors.Gold,
                onPrimary = MasjidColors.EmeraldDeep,
                secondary = MasjidColors.EmeraldLight,
                onSecondary = MasjidColors.Cream,
                background = MasjidColors.EmeraldDark,
                onBackground = MasjidColors.Cream,
                surface = MasjidColors.Emerald,
                onSurface = MasjidColors.Cream,
            ),
        content = content,
    )
}
