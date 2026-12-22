package com.blunderprint.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.util.Locale
import kotlin.math.roundToInt

/** Which join screen to show: a first setup, a phone the backend removed, or a phone whose sync was stopped. */
enum class JoinVariant { FIRST, REMOVED, STOPPED }

/**
 * The first screen of a phone that isn't connected yet (or was removed or stopped).
 * [error] is shown above the buttons when not null.
 */
@Composable
fun JoinScreen(variant: JoinVariant, error: String?, onScan: () -> Unit, onType: () -> Unit) {
    val (title, body) = when (variant) {
        JoinVariant.FIRST -> "Add this phone to Blunderprint" to listOf(
            "Your games and training come from your own backend, the one your PC syncs with.",
            "On your PC, open Settings › Sync and devices and press Add a device…, then scan the code it shows.",
        )
        JoinVariant.REMOVED -> "This phone was removed" to listOf(
            "Your backend doesn't know this phone any more, so sync is off here. What's on the phone stays.",
            "To connect again, press Add a device… on your PC and scan the new code.",
        )
        JoinVariant.STOPPED -> "Sync is off on this phone" to listOf(
            "What's on this phone stays, and your backend and your PC keep everything.",
            "To connect again, press Add a device… on your PC and scan the new code.",
        )
    }
    Column(Modifier.fillMaxSize().safeDrawingPadding().padding(16.dp)) {
        Column(
            modifier = Modifier.weight(1f).fillMaxWidth(),
            verticalArrangement = Arrangement.spacedBy(12.dp, Alignment.CenterVertically),
        ) {
            Text(title, fontSize = 22.sp, fontWeight = FontWeight.Bold, color = TextColor)
            body.forEach { line ->
                Text(line, fontSize = 15.sp, color = TextColor)
            }
        }
        Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            if (error != null) {
                Text(error, fontSize = 14.sp, color = CriticalTextColor)
            }
            PrimaryButton(text = "Scan the code", onClick = onScan)
            SecondaryButton(text = "Type the address and code", onClick = onType)
            if (variant == JoinVariant.FIRST) {
                Text(
                    "Nothing is sent until you connect.",
                    fontSize = 13.sp,
                    color = Text2Color,
                    textAlign = TextAlign.Center,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }
    }
}

/**
 * The manual setup screen: the backend address and the setup code, both from
 * "Add a device…" on the PC. [onConnect] gets the trimmed address and code.
 */
@Composable
fun TypeScreen(error: String?, onBack: () -> Unit, onConnect: (address: String, code: String) -> Unit) {
    var address by rememberSaveable { mutableStateOf("") }
    var code by rememberSaveable { mutableStateOf("") }
    Column(
        Modifier.fillMaxSize().safeDrawingPadding().padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        BackBar(title = "Type the address and code", backLabel = "Back", onBack = onBack)
        Text("Both are under the code in Add a device… on your PC.", fontSize = 15.sp, color = TextColor)
        OutlinedTextField(
            value = address,
            onValueChange = { address = it },
            label = { Text("Backend address") },
            placeholder = { Text("https://blunderprint-sync.….workers.dev") },
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
            singleLine = true,
            colors = fieldColors(),
            modifier = Modifier.fillMaxWidth(),
        )
        OutlinedTextField(
            value = code,
            onValueChange = { code = it },
            label = { Text("Setup code") },
            placeholder = { Text("8 letters and digits") },
            keyboardOptions = KeyboardOptions(
                capitalization = KeyboardCapitalization.Characters,
                imeAction = ImeAction.Done,
            ),
            singleLine = true,
            colors = fieldColors(),
            modifier = Modifier.fillMaxWidth(),
        )
        if (error != null) {
            Text(error, fontSize = 14.sp, color = CriticalTextColor)
        }
        Spacer(Modifier.weight(1f))
        PrimaryButton(
            text = "Connect this phone",
            enabled = address.isNotBlank() && code.isNotBlank(),
            onClick = { onConnect(address.trim(), code.trim()) },
        )
    }
}

/** The text fields' colours from the design system. */
@Composable
internal fun fieldColors() = OutlinedTextFieldDefaults.colors(
    focusedTextColor = TextColor,
    unfocusedTextColor = TextColor,
    focusedContainerColor = SurfaceColor,
    unfocusedContainerColor = SurfaceColor,
    focusedBorderColor = AccentTextColor,
    unfocusedBorderColor = BorderColor,
    focusedLabelColor = AccentTextColor,
    unfocusedLabelColor = Text2Color,
    focusedPlaceholderColor = Text2Color,
    unfocusedPlaceholderColor = Text2Color,
    cursorColor = AccentTextColor,
)

/**
 * The progress screen while the library downloads. [total] is 0 until the backend
 * says how many rows there are.
 */
@Composable
fun DownloadScreen(done: Int, total: Int) {
    Column(
        Modifier.fillMaxSize().safeDrawingPadding().padding(16.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(
            "Downloading your library",
            fontSize = 22.sp,
            fontWeight = FontWeight.Bold,
            color = TextColor,
            textAlign = TextAlign.Center,
        )
        Spacer(Modifier.height(16.dp))
        val bar = Modifier.fillMaxWidth().height(8.dp).clip(RoundedCornerShape(4.dp))
        if (total == 0) {
            Text("Connecting to your backend…", fontSize = 15.sp, color = Text2Color)
            Spacer(Modifier.height(12.dp))
            LinearProgressIndicator(
                modifier = bar,
                color = ProgressColor,
                trackColor = LineColor,
                strokeCap = StrokeCap.Round,
            )
        } else {
            val percent = (100.0 * done / total).roundToInt()
            Text(
                String.format(Locale.ENGLISH, "%,d of %,d rows · %d %%", done, total, percent),  // 1,234 as on the PC
                fontSize = 15.sp,
                color = TextColor,
                style = TextStyle(fontFeatureSettings = "tnum"),  // figures of one width, so the line doesn't jitter
            )
            Spacer(Modifier.height(12.dp))
            LinearProgressIndicator(
                progress = { done.toFloat() / total },
                modifier = bar,
                color = ProgressColor,
                trackColor = LineColor,
                strokeCap = StrokeCap.Round,
            )
        }
        Spacer(Modifier.height(16.dp))
        Text(
            "Keep Blunderprint open until it's done. It takes a few seconds.",
            fontSize = 14.sp,
            color = Text2Color,
            textAlign = TextAlign.Center,
        )
    }
}
