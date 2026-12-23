package com.blunderprint.app.ui

import androidx.compose.foundation.background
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.DailyGame
import com.blunderprint.app.Milestone
import com.blunderprint.app.Milestones
import com.blunderprint.app.PlanAction
import com.blunderprint.app.PlanDay
import com.blunderprint.app.PlanFocus
import com.blunderprint.app.PlanTaskRow
import com.blunderprint.app.PlanView

/**
 * The Plan place: the title and the week's minutes, this week's focus with its action ([onFocus]), the seven days
 * with their tasks, and the footer. A tick calls [onTick] with the task's id, its day's date and the new state; the
 * core's toast of the tick shows in a snackbar. Changing the week stays on the PC. [plan] is null while loading.
 */
@Composable
fun PlanScreen(
    plan: PlanView?,
    onFocus: (PlanAction) -> Unit,
    onTick: (Int, String, Boolean) -> Unit,
    onToday: () -> Unit,
    onTrain: () -> Unit,
    onGames: () -> Unit,
    onProgress: () -> Unit,
    onMilestone: (Int, Boolean) -> Unit = { _, _ -> },
    onDaily: (Boolean) -> Unit = {},
) {
    val snackbar = remember { SnackbarHostState() }
    LaunchedEffect(plan) {
        val message = plan?.toast.orEmpty()
        if (message.isNotEmpty()) snackbar.showSnackbar(message)
    }

    Scaffold(
        containerColor = BackgroundColor,
        snackbarHost = { SnackbarHost(snackbar) },
        bottomBar = {
            PlacesBar(
                selected = Place.PLAN,
                onToday = onToday,
                onTrain = onTrain,
                onGames = onGames,
                onProgress = onProgress,
                onPlan = {},
            )
        },
    ) { padding ->
        Column(
            Modifier
                .fillMaxSize()
                .padding(padding)
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            if (plan == null) {
                Box(Modifier.fillMaxWidth().padding(top = 48.dp), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(color = ProgressColor)
                }
            } else {
                plan.problem?.let { problem ->
                    Card { Text(problem.text, fontSize = 14.sp, color = CriticalTextColor) }
                }
                Text(plan.title, fontSize = 24.sp, fontWeight = FontWeight.Bold, color = TextColor)
                Text(plan.sub, fontSize = 14.sp, color = Text2Color)
                plan.focus?.let { focus -> FocusCard(focus = focus, onFocus = onFocus) }
                plan.daily?.let { DailyCard(daily = it, onDaily = onDaily) }
                plan.days.forEach { day -> DayCard(day = day, onTick = onTick) }
                if (plan.booksLine.isNotEmpty()) {
                    Text(plan.booksLine, fontSize = 14.sp, color = TextColor)
                }
                plan.milestones?.let { MilestonesCard(milestones = it, onMilestone = onMilestone) }
                Text(plan.footer, fontSize = 13.sp, color = Text2Color)
            }
        }
    }
}

/** The switch that puts a slow game and its analysis on every day. */
@Composable
private fun DailyCard(daily: DailyGame, onDaily: (Boolean) -> Unit) {
    Card {
        Row(
            Modifier
                .fillMaxWidth()
                .toggleable(value = daily.on, role = Role.Switch, onValueChange = onDaily),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(daily.title, fontSize = 15.sp, fontWeight = FontWeight.Bold, color = TextColor)
                Text(daily.text, fontSize = 13.sp, color = Text2Color)
            }
            Switch(checked = daily.on, onCheckedChange = null)
        }
    }
}

/** The milestones of your phase. One the app counts has its bar; the others are ticked by hand ([onMilestone]). */
@Composable
private fun MilestonesCard(milestones: Milestones, onMilestone: (Int, Boolean) -> Unit) {
    Card {
        Text(milestones.title, fontSize = 15.sp, fontWeight = FontWeight.Bold, color = TextColor)
        Text(milestones.text, fontSize = 13.sp, color = Text2Color)
        Spacer(Modifier.height(8.dp))
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            milestones.rows.forEach { row -> MilestoneLine(row = row, onMilestone = onMilestone) }
        }
    }
}

@Composable
private fun MilestoneLine(row: Milestone, onMilestone: (Int, Boolean) -> Unit) {
    val base = Modifier
        .fillMaxWidth()
        .clip(RoundedCornerShape(8.dp))
        .background(Surface2Color)
        .defaultMinSize(minHeight = 48.dp)
        .padding(horizontal = 12.dp, vertical = 8.dp)
    Row(
        if (row.tickable) {
            base.toggleable(value = row.done, role = Role.Checkbox, onValueChange = { onMilestone(row.id, !row.done) })
        } else {
            base
        },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (row.tickable) {
            Checkbox(
                checked = row.done,
                onCheckedChange = null,
                colors = CheckboxDefaults.colors(
                    checkedColor = AccentTextColor,
                    uncheckedColor = BorderColor,
                    checkmarkColor = BackgroundColor,
                ),
            )
        }
        Column(
            Modifier.weight(1f).padding(start = if (row.tickable) 8.dp else 0.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            Text(row.title, fontSize = 15.sp, color = TextColor)
            if (row.line.isNotEmpty()) {
                Text(row.line, fontSize = 13.sp, color = if (row.done) GoodTextColor else Text2Color)
            }
            row.share?.let { share ->
                Box(Modifier.fillMaxWidth().height(6.dp).clip(RoundedCornerShape(3.dp)).background(BorderColor)) {
                    Box(Modifier.fillMaxWidth(share.toFloat().coerceIn(0f, 1f)).height(6.dp).background(AccentColor))
                }
            }
        }
    }
}

/** This week's focus, its advice, and the button that starts its practice or its puzzles, when there is one. */
@Composable
private fun FocusCard(focus: PlanFocus, onFocus: (PlanAction) -> Unit) {
    val action = focus.action?.takeIf { it.kind.isNotEmpty() }
    Card(background = AccentSoftColor, border = AccentLineColor) {
        Text(
            "This week's focus: ${focus.title}",
            fontSize = 15.sp,
            fontWeight = FontWeight.Bold,
            color = TextColor,
        )
        Text(focus.text, fontSize = 14.sp, color = Text2Color)
        if (action != null) {
            Spacer(Modifier.height(6.dp))
            PrimaryButton(text = action.label, onClick = { onFocus(action) })
        }
    }
}

/** One day: its name, the "Today" mark, its minutes or "Rest day", and its tasks. */
@Composable
private fun DayCard(day: PlanDay, onTick: (Int, String, Boolean) -> Unit) {
    Card {
        Row(
            Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Text(day.name, fontSize = 15.sp, fontWeight = FontWeight.Bold, color = TextColor)
            if (day.today) {
                Badge(text = "Today", style = "badge")
            }
            Spacer(Modifier.weight(1f))
            Text(day.minutesText, fontSize = 13.sp, color = Text2Color)
        }
        if (day.tasks.isNotEmpty()) {
            Spacer(Modifier.height(4.dp))
        }
        day.tasks.forEach { task ->
            PlanTaskLine(task = task, date = day.date, onTick = onTick)
        }
    }
}

/**
 * One task of the week: a whole-row checkbox when it can be ticked here (today and the past days of this week),
 * its title and area line, and its minutes. A task that can't be ticked has no box.
 */
@Composable
private fun PlanTaskLine(task: PlanTaskRow, date: String, onTick: (Int, String, Boolean) -> Unit) {
    val shape = RoundedCornerShape(8.dp)
    val base = Modifier
        .fillMaxWidth()
        .clip(shape)
        .background(Surface2Color, shape)
        .defaultMinSize(minHeight = 48.dp)
        .padding(horizontal = 12.dp, vertical = 4.dp)
    Row(
        if (task.tickable) {
            base.toggleable(
                value = task.done,
                role = Role.Checkbox,
                onValueChange = { onTick(task.id, date, !task.done) },
            )
        } else {
            base
        },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (task.tickable) {
            Checkbox(
                checked = task.done,
                onCheckedChange = null,
                colors = CheckboxDefaults.colors(
                    checkedColor = AccentTextColor,
                    uncheckedColor = BorderColor,
                    checkmarkColor = BackgroundColor,
                ),
            )
        }
        Column(
            Modifier.weight(1f).padding(start = if (task.tickable) 8.dp else 0.dp),
            verticalArrangement = Arrangement.spacedBy(2.dp),
        ) {
            Text(
                task.title,
                fontSize = 15.sp,
                color = if (task.done) Text2Color else TextColor,
                textDecoration = if (task.done) TextDecoration.LineThrough else null,
            )
            Text(task.line2, fontSize = 13.sp, color = Text2Color)
        }
        Text(task.minutesText, fontSize = 13.sp, color = Text2Color, modifier = Modifier.padding(start = 8.dp))
    }
}
