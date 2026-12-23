package com.blunderprint.app.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.R
import com.blunderprint.app.EboardHandoff
import com.blunderprint.app.TrainMenu

/**
 * The Train screen: the Drill, the Puzzles, the Endgames and the exercises on your own games ([onOwn] with their
 * kind), each with the line the core gives it, and the places bar. [menu] is null while loading. [notice] is what leaving the drill logged, shown until the next start.
 */
@Composable
fun TrainScreen(
    menu: TrainMenu?,
    notice: String?,
    onDrill: () -> Unit,
    onPuzzles: () -> Unit,
    onEndgames: () -> Unit,
    onBooks: () -> Unit,
    onToday: () -> Unit,
    onGames: () -> Unit,
    onProgress: () -> Unit,
    onPlan: () -> Unit,
    handoff: EboardHandoff? = null,
    onPlay: () -> Unit = {},
    onTakeBack: () -> Unit = {},
    onOwn: (String) -> Unit = {},
) {
    Column(Modifier.fillMaxSize().safeDrawingPadding()) {
        Column(
            Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text("Train", fontSize = 24.sp, fontWeight = FontWeight.Bold, color = TextColor)
            handoff?.takeIf { it.on }?.let { hand ->
                Card {
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(hand.banner, fontSize = 14.sp, color = TextColor)
                        SecondaryButton(text = hand.button, onClick = onTakeBack)
                    }
                }
            }
            if (menu == null) {
                Box(Modifier.fillMaxWidth().padding(top = 48.dp), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(color = ProgressColor)
                }
            } else {
                PlaceRow(title = "Drill", line = menu.drillLine, onClick = onDrill)
                PlaceRow(title = "Puzzles", line = menu.puzzlesLine, onClick = onPuzzles)
                PlaceRow(title = "Endgames", line = menu.endgamesLine, onClick = onEndgames)
                menu.own.forEach { place -> PlaceRow(title = place.title, line = place.line, onClick = { onOwn(place.kind) }) }
                PlaceRow(
                    title = "Play",
                    line = "Real games on Lichess, on the screen or the Pegasus.",
                    onClick = onPlay,
                )
                PlaceRow(
                    title = "Books",
                    line = "Photograph pages of your exercise books; solve them here.",
                    onClick = onBooks,
                )
                if (menu.waitingLine.isNotEmpty()) {
                    Text(menu.waitingLine, fontSize = 13.sp, color = Text2Color)
                }
            }
            notice?.let { Text(it, fontSize = 14.sp, color = TextColor) }
        }
        PlacesBar(
            selected = Place.TRAIN,
            onToday = onToday,
            onTrain = {},
            onGames = onGames,
            onProgress = onProgress,
            onPlan = onPlan,
        )
    }
}

/** One row of Train: its name and line, and a chevron. */
@Composable
private fun PlaceRow(title: String, line: String, onClick: () -> Unit) {
    Card(modifier = Modifier.clickable(role = Role.Button, onClick = onClick)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Text(title, fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = TextColor)
                Text(line, fontSize = 13.sp, color = Text2Color)
            }
            Icon(
                painter = painterResource(R.drawable.ic_chevron_right),
                contentDescription = null,
                tint = Text2Color,
            )
        }
    }
}
