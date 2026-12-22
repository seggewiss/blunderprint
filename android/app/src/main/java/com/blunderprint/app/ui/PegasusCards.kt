package com.blunderprint.app.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.EboardSettings
import com.blunderprint.app.LichessSettings
import com.blunderprint.app.Pegasus

/**
 * The "Electronic board" card of Settings: the title and description, the status line, the reconnect line and the
 * buttons, in the core's order. Connect asks for the Bluetooth permission first; a refusal is reported to the core.
 * [onButton] gets the id of the button: "connect", "disconnect" or "forget".
 */
@Composable
fun EboardCard(settings: EboardSettings, onButton: (String) -> Unit) {
    val context = LocalContext.current
    val askPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { granted ->
        if (granted.values.all { it }) onButton("connect") else Pegasus.denied()
    }
    Card {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(settings.title, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = TextColor)
            Text(settings.description, fontSize = 13.sp, color = Text2Color)
            Text(settings.status, fontSize = 14.sp, color = TextColor)
            if (settings.reconnectLine.isNotEmpty()) {
                Text(settings.reconnectLine, fontSize = 13.sp, color = Text2Color)
            }
            settings.buttons.forEach { button ->
                when (button.id) {
                    "connect" -> PrimaryButton(text = button.label) {
                        if (Pegasus.hasPermission(context)) {
                            onButton("connect")
                        } else {
                            askPermission.launch(Pegasus.permissions())
                        }
                    }
                    "permission" -> SecondaryButton(
                        text = button.label,
                        onClick = { askPermission.launch(Pegasus.permissions()) },
                    )
                    else -> SecondaryButton(text = button.label, onClick = { onButton(button.id) })
                }
            }
        }
    }
}

/**
 * The "Lichess" card of Settings: its words, the error of the last sign-in ([error]) and the buttons. Connect and
 * "Connect again" are the main action; the others are secondary. [onButton] gets the button's id.
 */
@Composable
fun LichessCard(settings: LichessSettings, error: String?, onButton: (String) -> Unit) {
    Card {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(settings.title, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = TextColor)
            Text(settings.text, fontSize = 14.sp, color = TextColor)
            error?.let { Text(it, fontSize = 14.sp, color = CriticalTextColor) }
            settings.buttons.forEach { button ->
                if (button.id == "connect" || button.id == "again") {
                    PrimaryButton(text = button.label, onClick = { onButton(button.id) })
                } else {
                    SecondaryButton(text = button.label, onClick = { onButton(button.id) })
                }
            }
        }
    }
}

/**
 * The board's line under a board screen, such as "Pegasus: your move · battery 80%". A tap runs [onClick]: the
 * settings when the board is connected, the connection when it isn't.
 */
@Composable
fun PegasusLine(line: String, onClick: () -> Unit) {
    Text(
        line,
        fontSize = 13.sp,
        color = Text2Color,
        modifier = Modifier
            .fillMaxWidth()
            .clickable(role = Role.Button, onClick = onClick)
            .padding(horizontal = 16.dp, vertical = 8.dp),
    )
}
