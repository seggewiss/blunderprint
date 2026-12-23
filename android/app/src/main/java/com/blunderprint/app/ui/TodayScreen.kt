package com.blunderprint.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Checkbox
import androidx.compose.ui.res.painterResource
import com.blunderprint.app.R
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.BestMove
import com.blunderprint.app.DayPick
import com.blunderprint.app.PlanTask
import com.blunderprint.app.TaskAction
import com.blunderprint.app.Today
import kotlin.math.max

/**
 * The Today screen: the hero box with Start training ([onStartTraining]), your best move of the week when there is one
 * (a tap calls [onBestMove]), the games line, the exercise picked for the day ([onPick]), the day's tasks (ticking one
 * calls [onTick], its button [onAction]), the week's progress and the focus. The places bar at the bottom opens Train, Games, Progress and
 * Plan with [onTrain], [onGames], [onProgress] and [onPlan]. [today] is null while loading.
 */
@Composable
fun TodayScreen(
    today: Today?,
    onTick: (id: Int, done: Boolean) -> Unit,
    onSettings: () -> Unit,
    onStartTraining: () -> Unit,
    onBestMove: (BestMove) -> Unit,
    onTrain: () -> Unit,
    onGames: () -> Unit,
    onProgress: () -> Unit,
    onPlan: () -> Unit,
    onPick: (DayPick) -> Unit = {},
    onAction: (TaskAction) -> Unit = {},
) {
    Column(Modifier.fillMaxSize().safeDrawingPadding()) {
    LazyColumn(
        modifier = Modifier.weight(1f).fillMaxWidth(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            Row(Modifier.fillMaxWidth()) {
                Text(
                    "Today",
                    fontSize = 24.sp,
                    fontWeight = FontWeight.Bold,
                    color = TextColor,
                    modifier = Modifier.alignByBaseline(),
                )
                if (today != null) {
                    Spacer(Modifier.width(8.dp))
                    Text(
                        today.date,
                        fontSize = 14.sp,
                        color = Text2Color,
                        modifier = Modifier.alignByBaseline(),
                    )
                }
                Spacer(Modifier.weight(1f))
                IconButton(onClick = onSettings) {
                    Icon(painterResource(R.drawable.ic_settings), contentDescription = "Settings", tint = TextColor)
                }
            }
        }
        if (today == null) {
            item {
                Box(Modifier.fillMaxWidth().padding(top = 48.dp), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(color = ProgressColor)
                }
            }
        } else {
            today.problem?.let { problem ->
                item {
                    Card {
                        Text(problem.text, fontSize = 14.sp, color = CriticalTextColor)
                    }
                }
            }
            item {
                Card(background = AccentSoftColor, border = AccentLineColor) {
                    Text(today.heroTitle, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
                    Text(today.heroLine, fontSize = 14.sp, color = Text2Color)
                    Spacer(Modifier.height(6.dp))
                    PrimaryButton(text = "Start training", onClick = onStartTraining)
                }
            }
            today.bestMove?.let { best ->
                item {
                    Card(
                        modifier = Modifier
                            .clip(RoundedCornerShape(12.dp))
                            .clickable(role = Role.Button, onClick = { onBestMove(best) }),
                        background = GoodSoftColor,
                        border = GoodLineColor,
                    ) {
                        Text(best.title, fontSize = 13.sp, color = GoodText2Color)
                        Text(best.text, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
                        Text(best.line, fontSize = 13.sp, color = GoodText2Color)
                    }
                }
            }
            if (today.gamesLine.isNotEmpty()) {
                item {
                    Card {
                        Text(today.gamesLine, fontSize = 14.sp, color = TextColor)
                    }
                }
            }
            today.pick?.let { pick ->
                item { SectionLabel("Picked for you") }
                item { PickCard(pick = pick, onPick = onPick) }
            }
            item { SectionLabel("Your day") }
            if (today.restDay.isNotEmpty()) {
                item { Text(today.restDay, fontSize = 15.sp, color = Text2Color) }
            } else {
                items(today.tasks, key = { it.id }) { task ->
                    TaskRow(task = task, onTick = onTick, onAction = onAction)
                }
            }
            item {
                val fraction = (today.weekMinutes.toFloat() / max(1, today.weekGoal)).coerceIn(0f, 1f)
                Card {
                    Row(
                        Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text("This week", fontSize = 15.sp, fontWeight = FontWeight.Bold, color = TextColor)
                        Text(today.weekLine, fontSize = 14.sp, color = Text2Color)
                    }
                    Spacer(Modifier.height(8.dp))
                    Box(
                        Modifier
                            .fillMaxWidth()
                            .height(8.dp)
                            .clip(RoundedCornerShape(4.dp))
                            .background(LineColor),
                    ) {
                        Box(
                            Modifier
                                .fillMaxWidth(fraction)
                                .height(8.dp)
                                .background(ProgressColor),
                        )
                    }
                }
            }
            item {
                Card(background = AccentChipColor, border = AccentLineColor, corner = 8.dp) {
                    Text(
                        buildAnnotatedString {
                            withStyle(SpanStyle(fontWeight = FontWeight.Bold)) {
                                append("This week's focus: ${today.focusTitle}")
                            }
                            append(" ")
                            append(today.focusText)
                        },
                        fontSize = 14.sp,
                        color = TextColor,
                    )
                }
            }
        }
    }
    PlacesBar(
        selected = Place.TODAY,
        onToday = {},
        onTrain = onTrain,
        onGames = onGames,
        onProgress = onProgress,
        onPlan = onPlan,
    )
    }
}

/** The exercise of the day: its title, how long it takes, why it's this one, and its button until it's done. */
@Composable
private fun PickCard(pick: DayPick, onPick: (DayPick) -> Unit) {
    Card {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Text(pick.title, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
            Text(pick.minutesText, fontSize = 13.sp, color = if (pick.done) GoodTextColor else Text2Color)
        }
        Text(pick.line, fontSize = 14.sp, color = Text2Color)
        if (pick.button.isNotEmpty()) {
            Spacer(Modifier.height(8.dp))
            SecondaryButton(text = pick.button, onClick = { onPick(pick) })
        }
    }
}

/**
 * One task of the day: a whole-row checkbox with its title, its line and its minutes. A task that starts something has
 * its button there instead of the minutes until it's done.
 */
@Composable
private fun TaskRow(task: PlanTask, onTick: (Int, Boolean) -> Unit, onAction: (TaskAction) -> Unit) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(8.dp))
            .background(Surface2Color)
            .defaultMinSize(minHeight = 48.dp)
            .toggleable(
                value = task.done,
                role = Role.Checkbox,
                onValueChange = { onTick(task.id, !task.done) },
            )
            .semantics(mergeDescendants = true) { contentDescription = "Done: ${task.title}" }
            .padding(horizontal = 12.dp, vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Checkbox(
            checked = task.done,
            onCheckedChange = null,
            colors = CheckboxDefaults.colors(
                checkedColor = AccentTextColor,
                uncheckedColor = BorderColor,
                checkmarkColor = BackgroundColor,
            ),
        )
        Column(Modifier.weight(1f).padding(start = 8.dp, end = 8.dp, top = 4.dp, bottom = 4.dp)) {
            Text(
                task.title,
                fontSize = 15.sp,
                color = if (task.done) Text2Color else TextColor,
                textDecoration = if (task.done) TextDecoration.LineThrough else null,
            )
            if (task.line.isNotEmpty()) Text(task.line, fontSize = 13.sp, color = Text2Color)
        }
        val action = task.action
        if (action != null && !task.done) {
            TextButton(onClick = { onAction(action) }) {
                Text(action.label, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = AccentTextColor)
            }
        } else {
            Text("${task.minutes} min", fontSize = 13.sp, color = Text2Color)
        }
    }
}
