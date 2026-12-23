package com.blunderprint.app.ui

import android.content.Context
import android.content.Intent
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.R
import com.blunderprint.app.Category
import com.blunderprint.app.Solution
import com.blunderprint.app.Spans
import com.blunderprint.app.Turn
import com.blunderprint.app.Verdict

/** The five places of the bar at the bottom of Today, Train, Games, Progress and Plan. */
enum class Place { TODAY, TRAIN, GAMES, PROGRESS, PLAN }

/**
 * The top line of a session: [text] (the counter, or the screen's name), then × ([close] true, "Leave the session")
 * or a back arrow. [onClose] is called for either.
 */
@Composable
fun SessionTop(text: String, close: Boolean, label: String, onClose: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().defaultMinSize(minHeight = 44.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        IconButton(onClick = onClose, modifier = Modifier.size(44.dp)) {
            Icon(
                painter = painterResource(if (close) R.drawable.ic_close else R.drawable.ic_back),
                contentDescription = label,
                tint = TextColor,
            )
        }
        Text(
            text,
            fontSize = 13.sp,
            color = Text2Color,
            modifier = Modifier.weight(1f).padding(start = 4.dp),
        )
    }
}

/** Whose turn it is: a disc in that side's colour, the words, and the last move in its own box. */
@Composable
fun TurnLine(turn: Turn) {
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            val disc = if (turn.color == "white") Color(0xFFF5F5F5) else Color(0xFF111111)
            Box(
                Modifier
                    .size(24.dp)
                    .clip(CircleShape)
                    .background(disc)
                    .border(2.dp, Text2Color, CircleShape),
            ) {}
            Text(turn.text, fontSize = 24.sp, fontWeight = FontWeight.Bold, color = TextColor)
        }
        turn.last?.let { move ->
            Row(
                Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(8.dp))
                    .background(Surface2Color)
                    .padding(horizontal = 12.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Box(
                    Modifier
                        .size(18.dp)
                        .clip(RoundedCornerShape(4.dp))
                        .background(Brush.linearGradient(0.5f to Color(0xFFCDD26A), 0.5f to Color(0xFFAAA23B))),
                ) {}
                Text("Last move", fontSize = 14.sp, color = Text2Color)
                Text(move, fontSize = 20.sp, fontWeight = FontWeight.Bold, color = TextColor)
            }
        }
    }
}

/** A locked card's or puzzle's verdict, in the colours of its kind, with the grade line under it. */
@Composable
fun VerdictBox(verdict: Verdict) {
    val (background, foreground) = when (verdict.kind) {
        "solved" -> GoodSoftColor to GoodTextColor
        "sound" -> WarningSoftColor to WarningTextColor
        else -> CriticalSoftColor to CriticalTextColor
    }
    Column(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(8.dp))
            .background(background)
            .padding(horizontal = 14.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(5.dp),
    ) {
        Text(verdict.title, fontSize = 19.sp, fontWeight = FontWeight.Bold, color = foreground)
        Text(verdict.note, fontSize = 14.sp, color = TextColor)
        if (verdict.grade.isNotEmpty()) {
            Text(spansText(verdict.grade), fontSize = 13.sp, color = Color(0xFFC8C8C8))
        }
    }
}

/**
 * The move that is wanted: its title and reason, "The move" and "Your move" when there is a line of yours, and the
 * line with the move on the board highlighted. ← → (onStep -1 and 1) step through it.
 */
@Composable
fun SolutionBox(solution: Solution, onStep: (Int) -> Unit, onShow: (String) -> Unit) {
    Column(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(8.dp))
            .background(Surface2Color)
            .padding(horizontal = 14.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Text(solution.title, fontSize = 15.sp, fontWeight = FontWeight.Bold, color = TextColor)
        Text(solution.reason, fontSize = 14.sp, color = Color(0xFFD6D6D6))
        if (solution.yours) {
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Segment(
                    label = "The move",
                    selected = solution.showing != "yours",
                    onClick = { onShow("move") },
                    modifier = Modifier.weight(1f),
                )
                Segment(
                    label = "Your move",
                    selected = solution.showing == "yours",
                    onClick = { onShow("yours") },
                    modifier = Modifier.weight(1f),
                )
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            StepButton(icon = R.drawable.ic_chevron_left, label = "Back one move", onClick = { onStep(-1) })
            StepButton(icon = R.drawable.ic_chevron_right, label = "Forward one move", onClick = { onStep(1) })
            Text(lineText(solution), fontSize = 13.sp, color = Text2Color, modifier = Modifier.weight(1f))
        }
    }
}

/** The kind of mistake (a pill), its detail, and the game move with its judgement. */
@Composable
fun CategoryBox(category: Category) {
    Column(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(8.dp))
            .background(Surface2Color)
            .padding(horizontal = 14.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Pill(category.pill)
            Text(category.detail, fontSize = 13.sp, color = Text2Color, modifier = Modifier.weight(1f))
        }
        Text(spansText(category.line), fontSize = 14.sp, color = TextColor)
    }
}

/** The bar of places at the bottom of Today, Train, Games, Progress and Plan. [selected] is the place shown. */
@Composable
fun PlacesBar(
    selected: Place,
    onToday: () -> Unit,
    onTrain: () -> Unit,
    onGames: () -> Unit,
    onProgress: () -> Unit,
    onPlan: () -> Unit,
) {
    Column(Modifier.fillMaxWidth().background(SurfaceColor)) {
        Box(Modifier.fillMaxWidth().height(1.dp).background(LineColor)) {}
        Row(Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 4.dp)) {
            PlaceItem(
                label = "Today",
                icon = R.drawable.ic_today,
                selected = selected == Place.TODAY,
                onClick = onToday,
                modifier = Modifier.weight(1f),
            )
            PlaceItem(
                label = "Train",
                icon = R.drawable.ic_train,
                selected = selected == Place.TRAIN,
                onClick = onTrain,
                modifier = Modifier.weight(1f),
            )
            PlaceItem(
                label = "Games",
                icon = R.drawable.ic_games,
                selected = selected == Place.GAMES,
                onClick = onGames,
                modifier = Modifier.weight(1f),
            )
            PlaceItem(
                label = "Progress",
                icon = R.drawable.ic_progress,
                selected = selected == Place.PROGRESS,
                onClick = onProgress,
                modifier = Modifier.weight(1f),
            )
            PlaceItem(
                label = "Plan",
                icon = R.drawable.ic_plan,
                selected = selected == Place.PLAN,
                onClick = onPlan,
                modifier = Modifier.weight(1f),
            )
        }
    }
}

/** Android's share sheet with the PGN as text, for mail, Drive or a chess app. */
fun sharePgn(context: Context, name: String, pgn: String) {
    val send = Intent(Intent.ACTION_SEND)
        .setType("text/plain")
        .putExtra(Intent.EXTRA_SUBJECT, name)
        .putExtra(Intent.EXTRA_TEXT, pgn)
    context.startActivity(Intent.createChooser(send, "Share PGN…"))
}

/** Styled text from the core as an AnnotatedString: the colour word, and "b" for bold. */
internal fun spansText(spans: Spans): AnnotatedString = buildAnnotatedString {
    spans.forEach { (style, text) ->
        val words = style.split(' ')
        val color = words.firstNotNullOfOrNull { styleColor(it) } ?: Color.Unspecified
        withStyle(SpanStyle(color = color, fontWeight = if ("b" in words) FontWeight.Bold else null)) {
            append(text)
        }
    }
}

/** The colour of one style word, or null for a word that is not a colour. */
internal fun styleColor(word: String): Color? = when (word) {
    "good" -> GoodTextColor
    "warning" -> WarningTextColor
    "serious" -> Color(0xFFF18A59)
    "critical" -> CriticalTextColor
    "muted" -> Text2Color
    "accent" -> AccentTextColor
    else -> null
}

/** The moves of the line, with the one on the board (the last of the first [Solution.at]) highlighted. */
private fun lineText(solution: Solution): AnnotatedString = buildAnnotatedString {
    solution.moves.forEachIndexed { index, move ->
        if (index > 0) append(" ")
        if (index == solution.at - 1) {
            withStyle(SpanStyle(color = TextColor, background = AccentLineColor)) { append(move) }
        } else {
            append(move)
        }
    }
}

/** One half of the "The move" / "Your move" control. */
@Composable
internal fun Segment(label: String, selected: Boolean, onClick: () -> Unit, modifier: Modifier) {
    val shape = RoundedCornerShape(6.dp)
    Box(
        modifier
            .heightIn(min = 40.dp)
            .clip(shape)
            .background(if (selected) AccentChipColor else SurfaceColor)
            .border(1.dp, if (selected) AccentLineColor else BorderColor, shape)
            .clickable(role = Role.Button, onClick = onClick)
            .padding(horizontal = 4.dp, vertical = 4.dp),
        contentAlignment = Alignment.Center,
    ) {
        // A long label (Games that don't (3)) takes two lines; the segment grows with it instead of cutting it off.
        Text(
            label,
            fontSize = 13.sp,
            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
            color = TextColor,
            textAlign = TextAlign.Center,
        )
    }
}

/** A 44 dp arrow button of the solution's line. */
@Composable
private fun StepButton(icon: Int, label: String, onClick: () -> Unit) {
    val shape = RoundedCornerShape(6.dp)
    Box(
        Modifier
            .size(44.dp)
            .clip(shape)
            .background(SurfaceColor)
            .border(1.dp, BorderColor, shape)
            .clickable(role = Role.Button, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Icon(painter = painterResource(icon), contentDescription = label, tint = TextColor)
    }
}

/** The pill of a category: accent text on the accent chip. With [good] the green pill of a good move. */
@Composable
internal fun Pill(text: String, good: Boolean = false) {
    val shape = RoundedCornerShape(11.dp)
    Box(
        Modifier
            .height(22.dp)
            .clip(shape)
            .background(if (good) GoodSoftColor else AccentChipColor)
            .border(1.dp, if (good) GoodLineColor else AccentLineColor, shape)
            .padding(horizontal = 10.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(text, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = if (good) GoodTextColor else AccentTextColor)
    }
}

/** One place of the bar: its icon and name, in the accent colour when it is the place shown. */
@Composable
private fun PlaceItem(label: String, icon: Int, selected: Boolean, onClick: () -> Unit, modifier: Modifier) {
    val color = if (selected) AccentTextColor else Text2Color
    Column(
        modifier
            .defaultMinSize(minHeight = 52.dp)
            .clickable(role = Role.Tab, onClick = onClick)
            .padding(vertical = 4.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Icon(painter = painterResource(icon), contentDescription = null, tint = color, modifier = Modifier.size(22.dp))
        Text(label, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = color)
    }
}
