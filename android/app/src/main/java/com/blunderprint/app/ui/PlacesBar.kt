package com.blunderprint.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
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

/** The five places of the bar at the bottom of Today, Train, Games, Progress and Plan. */
enum class Place(val label: String, val icon: Int) {
    TODAY("Today", R.drawable.ic_today),
    TRAIN("Train", R.drawable.ic_train),
    GAMES("Games", R.drawable.ic_games),
    PROGRESS("Progress", R.drawable.ic_progress),
    PLAN("Plan", R.drawable.ic_plan),
}

/** The bar of places. [selected] is the place shown, and a tap on one calls [onPlace] with it. */
@Composable
fun PlacesBar(selected: Place, onPlace: (Place) -> Unit) {
    Column(Modifier.fillMaxWidth().background(SurfaceColor)) {
        Box(Modifier.fillMaxWidth().height(1.dp).background(LineColor)) {}
        Row(Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 4.dp)) {
            Place.entries.forEach { place ->
                PlaceItem(
                    place = place,
                    selected = place == selected,
                    onClick = { onPlace(place) },
                    modifier = Modifier.weight(1f),
                )
            }
        }
    }
}

/** One place of the bar: its icon and name, in the accent colour when it is the place shown. */
@Composable
private fun PlaceItem(place: Place, selected: Boolean, onClick: () -> Unit, modifier: Modifier) {
    val color = if (selected) AccentTextColor else Text2Color
    Column(
        modifier
            .defaultMinSize(minHeight = 52.dp)
            .clickable(role = Role.Tab, onClick = onClick)
            .padding(vertical = 4.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Icon(painter = painterResource(place.icon), contentDescription = null, tint = color, modifier = Modifier.size(22.dp))
        Text(place.label, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = color)
    }
}
