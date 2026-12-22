package com.blunderprint.app.ui

import android.Manifest
import android.content.Context
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.minimumInteractiveComponentSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.AnalysisSettings
import com.blunderprint.app.Device
import com.blunderprint.app.EboardSettings
import com.blunderprint.app.LichessSettings
import com.blunderprint.app.SyncScreen as SyncState

/**
 * The Sync and devices screen: the sync state, the Analysis switch ([analysis], null while loading), the devices on
 * the backend, and stopping sync on this phone. [screen] is null while loading. The remove and stop
 * confirmations are shown by the caller.
 */
@Composable
fun SyncScreen(
    screen: SyncState?,
    analysis: AnalysisSettings?,
    onBack: () -> Unit,
    onSyncNow: () -> Unit,
    onRemove: (Device) -> Unit,
    onStop: () -> Unit,
    onAnalysis: (Boolean) -> Unit,
    eboard: EboardSettings? = null,
    lichess: LichessSettings? = null,
    lichessError: String? = null,
    onBoard: (String) -> Unit = {},
    onLichess: (String) -> Unit = {},
) {
    Column(
        Modifier.fillMaxSize().safeDrawingPadding().padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        BackBar(title = "Sync and devices", backLabel = "Back to Today", onBack = onBack)
        if (screen == null) {
            Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
                CircularProgressIndicator(color = ProgressColor)
            }
        } else {
            Column(
                Modifier.weight(1f).verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                screen.problem?.let { problem ->
                    Card {
                        Text(problem.text, fontSize = 14.sp, color = CriticalTextColor)
                    }
                }
                Card {
                    Row(
                        Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        Badge(text = screen.badge, style = screen.style)
                        Text(
                            screen.text,
                            fontSize = 14.sp,
                            color = Text2Color,
                            modifier = Modifier.weight(1f),
                        )
                        if (screen.button.isNotEmpty()) {
                            SecondaryButton(
                                text = screen.button,
                                onClick = onSyncNow,
                                modifier = Modifier.height(40.dp).minimumInteractiveComponentSize(),
                            )
                        }
                    }
                    screen.rows.forEachIndexed { index, row ->
                        val (label, value) = row
                        if (index == 0) {
                            Text("$label: $value", fontSize = 14.sp, color = TextColor, modifier = Modifier.padding(top = 8.dp))
                        } else {
                            Text("$label: $value", fontSize = 13.sp, color = Text2Color, modifier = Modifier.padding(top = 4.dp))
                        }
                    }
                    Text(screen.library, fontSize = 13.sp, color = Text2Color, modifier = Modifier.padding(top = 4.dp))
                }
                eboard?.let { settings -> EboardCard(settings = settings, onButton = onBoard) }
                lichess?.let { settings ->
                    LichessCard(settings = settings, error = lichessError, onButton = onLichess)
                }
                analysis?.let { settings ->
                    SectionLabel("Analysis")
                    AnalysisCard(settings = settings, onToggle = onAnalysis)
                }
                SectionLabel("Devices")
                Card {
                    screen.devices.forEach { device ->
                        Row(
                            Modifier.fillMaxWidth().defaultMinSize(minHeight = 48.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(12.dp),
                        ) {
                            Text(device.line, fontSize = 14.sp, color = TextColor, modifier = Modifier.weight(1f))
                            if (!device.you) {
                                SecondaryButton(
                                    text = "Remove…",
                                    onClick = { onRemove(device) },
                                    modifier = Modifier.height(40.dp).minimumInteractiveComponentSize(),
                                )
                            }
                        }
                    }
                    Text(
                        "To add a device, use Add a device… on your PC.",
                        fontSize = 13.sp,
                        color = Text2Color,
                        modifier = Modifier.padding(top = 4.dp),
                    )
                }
                Spacer(Modifier.height(4.dp))
            }
        }
        SecondaryButton(
            text = "Stop syncing on this phone…",
            onClick = onStop,
            danger = true,
        )
    }
}

/**
 * The Analysis card: the switch that analyses games while the phone charges, with its help and status lines.
 * The notification permission is asked once, when the card first shows or the switch goes on; analysis still runs
 * if it is refused.
 */
@Composable
private fun AnalysisCard(settings: AnalysisSettings, onToggle: (Boolean) -> Unit) {
    val context = LocalContext.current
    val preferences = context.getSharedPreferences("analysis", Context.MODE_PRIVATE)
    val askPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }
    fun askOnce() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return
        if (preferences.getBoolean("asked_notifications", false)) return
        preferences.edit().putBoolean("asked_notifications", true).apply()
        askPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
    }
    LaunchedEffect(Unit) { askOnce() }

    Card {
        Row(
            Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(settings.title, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = TextColor)
                Text(settings.help, fontSize = 13.sp, color = Text2Color)
                Text(settings.status, fontSize = 13.sp, color = Text2Color)
            }
            Switch(
                checked = settings.enabled,
                onCheckedChange = { on ->
                    if (on) askOnce()
                    onToggle(on)
                },
            )
        }
    }
}
