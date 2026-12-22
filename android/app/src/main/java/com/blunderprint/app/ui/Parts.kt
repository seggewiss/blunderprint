package com.blunderprint.app.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.ui.res.painterResource
import com.blunderprint.app.R
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** The main action of a screen: accent fill, white 15 sp semibold text, 48 dp high. */
@Composable
fun PrimaryButton(text: String, enabled: Boolean = true, onClick: () -> Unit) {
    Button(
        onClick = onClick,
        enabled = enabled,
        modifier = Modifier.fillMaxWidth().height(48.dp),
        shape = RoundedCornerShape(8.dp),
        colors = ButtonDefaults.buttonColors(
            containerColor = AccentColor,
            contentColor = Color.White,
            disabledContainerColor = AccentColor.copy(alpha = 0.4f),
            disabledContentColor = Color.White.copy(alpha = 0.6f),
        ),
    ) {
        Text(text, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
    }
}

/**
 * A secondary action: transparent with a 1 dp border. With [danger] the text is
 * critical red and the border is the danger line colour.
 */
@Composable
fun SecondaryButton(
    text: String,
    onClick: () -> Unit,
    danger: Boolean = false,
    modifier: Modifier = Modifier.fillMaxWidth().height(48.dp),
    enabled: Boolean = true,
) {
    OutlinedButton(
        onClick = onClick,
        enabled = enabled,
        modifier = modifier,
        shape = RoundedCornerShape(8.dp),
        border = BorderStroke(1.dp, if (danger) DangerLineColor else BorderColor),
        colors = ButtonDefaults.outlinedButtonColors(
            contentColor = if (danger) CriticalTextColor else TextColor,
        ),
    ) {
        Text(text, fontSize = 15.sp, fontWeight = FontWeight.Medium)
    }
}

/** A surface block: 1 dp border, rounded corners and 14 dp padding. */
@Composable
fun Card(
    modifier: Modifier = Modifier,
    background: Color = SurfaceColor,
    border: Color = LineColor,
    corner: Dp = 12.dp,
    content: @Composable ColumnScope.() -> Unit,
) {
    val shape = RoundedCornerShape(corner)
    Column(
        modifier = modifier
            .fillMaxWidth()
            .clip(shape)
            .background(background, shape)
            .border(1.dp, border, shape)
            .padding(14.dp),
        content = content,
    )
}

/** An upper-case section heading: 12 sp semibold, letter spaced, secondary text colour. */
@Composable
fun SectionLabel(text: String) {
    Text(
        text.uppercase(),
        fontSize = 12.sp,
        fontWeight = FontWeight.SemiBold,
        letterSpacing = 0.8.sp,
        color = Text2Color,
    )
}

/**
 * A small status pill, 24 dp high. [style] is one of "badge", "badgeMuted",
 * "badgeGood", "badgeWarning" or "badgeCritical" (anything else uses "badge").
 */
@Composable
fun Badge(text: String, style: String) {
    val (foreground, background) = when (style) {
        "badgeMuted" -> TextColor to LineColor
        "badgeGood" -> GoodTextColor to GoodSoftColor
        "badgeWarning" -> WarningTextColor to WarningSoftColor
        "badgeCritical" -> CriticalTextColor to CriticalSoftColor
        else -> AccentTextColor to AccentChipColor
    }
    Box(
        modifier = Modifier
            .height(24.dp)
            .clip(RoundedCornerShape(12.dp))
            .background(background)
            .padding(horizontal = 10.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(text, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = foreground)
    }
}

/** The title row of a sub-screen, with a back arrow whose description is [backLabel]. */
@Composable
fun BackBar(title: String, backLabel: String, onBack: () -> Unit) {
    Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        IconButton(onClick = onBack) {
            Icon(
                painter = painterResource(R.drawable.ic_back),
                contentDescription = backLabel,
                tint = TextColor,
            )
        }
        Text(title, fontSize = 22.sp, fontWeight = FontWeight.Bold, color = TextColor)
    }
}

/**
 * A confirmation dialog with Cancel ([dismiss]) and a confirm button. The confirm button is
 * filled with the danger colour.
 */
@Composable
fun ConfirmDialog(
    title: String,
    text: String,
    confirm: String,
    onConfirm: () -> Unit,
    onDismiss: () -> Unit,
    dismiss: String = "Cancel",
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = SurfaceColor,
        titleContentColor = TextColor,
        textContentColor = Text2Color,
        title = { Text(title, fontWeight = FontWeight.Bold) },
        text = { Text(text, fontSize = 15.sp) },
        confirmButton = {
            Button(
                onClick = onConfirm,
                colors = ButtonDefaults.buttonColors(
                    containerColor = DangerColor,
                    contentColor = Color.White,
                ),
            ) {
                Text(confirm)
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text(dismiss, color = TextColor)
            }
        },
    )
}
