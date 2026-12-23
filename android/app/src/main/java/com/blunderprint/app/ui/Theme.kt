package com.blunderprint.app.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

// Blunderprint design system colours (dark only).
val BackgroundColor = Color(0xFF0F0F0F)
val SurfaceColor = Color(0xFF191919)
val Surface2Color = Color(0xFF222222)
val LineColor = Color(0xFF2C2C2C)
val BorderColor = Color(0xFF3A3A3A)
val TextColor = Color(0xFFEFEFEF)
val Text2Color = Color(0xFFA8A8A8)
val AccentColor = Color(0xFF1F6FC9)
val AccentTextColor = Color(0xFF6AABF1)
val AccentSoftColor = Color(0xFF13202F)
val AccentLineColor = Color(0xFF24456B)
val AccentChipColor = Color(0xFF1B2B40)
val ProgressColor = Color(0xFF338CED)
val GoodTextColor = Color(0xFF53C556)
val GoodSoftColor = Color(0xFF173A22)
val GoodLineColor = Color(0xFF245A35)
val GoodText2Color = Color(0xFFC4D6C8)
val WarningTextColor = Color(0xFFFBB315)
val WarningSoftColor = Color(0xFF3A2F12)
val CriticalTextColor = Color(0xFFFF8D8D)
val CriticalSoftColor = Color(0xFF3D1A1A)
val DangerColor = Color(0xFFB3292A)
val DangerLineColor = Color(0xFF5A2A2A)

/** Wraps the app in the Blunderprint dark Material 3 theme. */
@Composable
fun BlunderprintTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = AccentColor,
            onPrimary = Color.White,
            background = BackgroundColor,
            onBackground = TextColor,
            surface = SurfaceColor,
            onSurface = TextColor,
            surfaceVariant = Surface2Color,
            onSurfaceVariant = Text2Color,
            outline = BorderColor,
            outlineVariant = LineColor,
            error = DangerColor,
            onError = Color.White,
        ),
        content = content,
    )
}
