package com.blunderprint.app.ui

import android.content.res.Configuration
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.ExerciseDone
import com.blunderprint.app.ExerciseLine
import com.blunderprint.app.ExerciseMark
import com.blunderprint.app.ExerciseResult
import com.blunderprint.app.ExerciseView
import com.blunderprint.app.R

/**
 * One exercise of a book's page, or a position of a page that is only played out. The board takes the moves until the
 * exercise is answered (a position takes them always). Under it: the words, the verdict ([ExerciseView.result]), the
 * book's mark card for another task ([ExerciseView.mark]), the line to step through ([ExerciseView.line], [onStep]
 * with -1 or 1), the buttons by their id (skip, show, next), and the page-done card when the page is finished.
 * [onScan] gets the next page's number to scan; [onBooks] goes back to the Books. [view] is null while it loads.
 * With a [boardKnown] Pegasus, an exercise before its first move has the "Set up on the board" button ([onSetup]).
 */
@Composable
fun ExerciseScreen(
    view: ExerciseView?,
    onBack: () -> Unit,
    onMove: (String) -> Unit,
    onStep: (Int) -> Unit,
    onMark: (Boolean) -> Unit,
    onSkip: () -> Unit,
    onShow: () -> Unit,
    onNext: () -> Unit,
    onScan: (Int?) -> Unit,
    onBooks: () -> Unit,
    boardKnown: Boolean,
    onSetup: () -> Unit,
) {
    val landscape = LocalConfiguration.current.orientation == Configuration.ORIENTATION_LANDSCAPE
    Column(Modifier.fillMaxSize().safeDrawingPadding()) {
        BackBar(title = view?.title.orEmpty(), backLabel = "Back to the book", onBack = onBack)
        if (view == null) {
            Box(Modifier.fillMaxWidth().padding(top = 48.dp), contentAlignment = Alignment.Center) {
                CircularProgressIndicator(color = ProgressColor)
            }
        } else if (landscape) {
            // The board on the left, as tall as the screen allows; the words and buttons scroll in a column on the right.
            Row(Modifier.weight(1f).fillMaxWidth()) {
                if (view.board != null) {
                    Box(Modifier.padding(16.dp).fillMaxHeight().aspectRatio(1f)) {
                        ExerciseBoard(view = view, onMove = onMove, modifier = Modifier)
                    }
                }
                Column(
                    Modifier
                        .weight(1f)
                        .fillMaxHeight()
                        .verticalScroll(rememberScrollState())
                        .padding(16.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    ExerciseDetails(view, onStep, onMark, onSkip, onShow, onNext, onScan, onBooks, boardKnown, onSetup)
                }
            }
        } else {
            ExerciseBoard(view = view, onMove = onMove, modifier = Modifier.padding(horizontal = 16.dp))
            Column(
                Modifier
                    .weight(1f)
                    .verticalScroll(rememberScrollState())
                    .padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                ExerciseDetails(view, onStep, onMark, onSkip, onShow, onNext, onScan, onBooks, boardKnown, onSetup)
            }
        }
    }
}

/** The exercise's board. Moves are taken until the exercise is answered or its mark shows (a position takes them always). */
@Composable
private fun ExerciseBoard(view: ExerciseView, onMove: (String) -> Unit, modifier: Modifier) {
    val playable = (!view.answered && view.mark == null) || view.kind == "positions"
    view.board?.let { board ->
        ChessBoard(board = board, onMove = onMove, modifier = modifier, interactive = playable)
    }
}

/** The words under the board, in order: the sub-line, a failure, the prompt and hint, the verdict, the booklet's mark, the
 * line, the buttons by id, "Set up on the board" (with a known Pegasus, before the first move), and the page-done
 * card. */
@Composable
private fun ExerciseDetails(
    view: ExerciseView,
    onStep: (Int) -> Unit,
    onMark: (Boolean) -> Unit,
    onSkip: () -> Unit,
    onShow: () -> Unit,
    onNext: () -> Unit,
    onScan: (Int?) -> Unit,
    onBooks: () -> Unit,
    boardKnown: Boolean,
    onSetup: () -> Unit,
) {
    if (view.sub.isNotEmpty()) {
        Text(view.sub, fontSize = 13.sp, color = Text2Color)
    }
    view.failure?.let { failure ->
        Text(failure.text, fontSize = 14.sp, color = CriticalTextColor)
    }
    if (view.prompt.isNotEmpty()) {
        Text(view.prompt, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
    }
    if (view.hint.isNotEmpty()) {
        Text(view.hint, fontSize = 14.sp, color = Text2Color)
    }
    view.result?.let { result -> ResultBox(result) }
    view.mark?.let { mark -> MarkCard(mark = mark, onMark = onMark) }
    view.line?.let { line -> LineRow(line = line, onStep = onStep) }
    view.buttons.forEach { button ->
        when (button.id) {
            "next" -> PrimaryButton(text = button.label, onClick = onNext)
            "show" -> SecondaryButton(text = button.label, onClick = onShow)
            "skip" -> SecondaryButton(text = button.label, onClick = onSkip)
            else -> Unit
        }
    }
    if (boardKnown && view.kind != "positions" && !view.answered && (view.line?.pos ?: 0) == 0) {
        SecondaryButton(text = "Set up on the board", onClick = onSetup)
    }
    view.done?.let { done -> DoneCard(done = done, onScan = onScan, onBooks = onBooks) }
}

/** The verdict of an exercise, in the colours of its kind: solved and right are green, sound orange, the rest red. */
@Composable
private fun ResultBox(result: ExerciseResult) {
    val (background, foreground) = when (result.kind) {
        "solved", "right" -> GoodSoftColor to GoodTextColor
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
        Text(result.title, fontSize = 19.sp, fontWeight = FontWeight.Bold, color = foreground)
        if (result.spans.isNotEmpty()) {
            Text(spansText(result.spans), fontSize = 14.sp, color = TextColor)
        }
        if (result.book.isNotEmpty()) {
            Text(result.book, fontSize = 13.sp, color = Text2Color)
        }
        if (result.grade.isNotEmpty()) {
            Text(spansText(result.grade), fontSize = 13.sp, color = Color(0xFFC8C8C8))
        }
    }
}

/** An exercise from another task: the book's answer is checked by hand, so the card asks Right or Wrong. */
@Composable
private fun MarkCard(mark: ExerciseMark, onMark: (Boolean) -> Unit) {
    Card {
        Text(mark.title, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
        if (mark.task.isNotEmpty()) {
            Text(mark.task, fontSize = 13.sp, color = Text2Color)
        }
        Text(mark.text, fontSize = 14.sp, color = TextColor)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            SecondaryButton(
                text = mark.right,
                onClick = { onMark(true) },
                modifier = Modifier.weight(1f).height(48.dp),
            )
            SecondaryButton(
                text = mark.wrong,
                onClick = { onMark(false) },
                modifier = Modifier.weight(1f).height(48.dp),
            )
        }
    }
}

/** The line of the exercise: two arrows to step through it, and its moves with the one on the board highlighted. */
@Composable
private fun LineRow(line: ExerciseLine, onStep: (Int) -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        LineStep(icon = R.drawable.ic_chevron_left, label = "Back one move", onClick = { onStep(-1) })
        LineStep(icon = R.drawable.ic_chevron_right, label = "Forward one move", onClick = { onStep(1) })
        Text(lineText(line), fontSize = 13.sp, color = Text2Color, modifier = Modifier.weight(1f))
    }
}

/** A 44 dp arrow of the line. */
@Composable
private fun LineStep(icon: Int, label: String, onClick: () -> Unit) {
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

/** The moves of the line, with the one on the board (the last of the first [ExerciseLine.pos]) highlighted. */
private fun lineText(line: ExerciseLine): AnnotatedString = buildAnnotatedString {
    line.labels.forEachIndexed { index, label ->
        if (index > 0) append(" ")
        if (index == line.pos - 1) {
            withStyle(SpanStyle(color = TextColor, background = AccentLineColor)) { append(label) }
        } else {
            append(label)
        }
    }
}

/**
 * The page-done card: its heading and text, then its buttons by id: "scan" scans the next page ([onScan] with the
 * page's number), "books" goes back to the Books ([onBooks]).
 */
@Composable
private fun DoneCard(done: ExerciseDone, onScan: (Int?) -> Unit, onBooks: () -> Unit) {
    Card {
        Text(done.title, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
        Text(done.text, fontSize = 14.sp, color = Text2Color)
    }
    done.buttons.forEach { button ->
        if (button.id == "scan") {
            PrimaryButton(text = button.label, onClick = { onScan(done.nextPage) })
        } else {
            SecondaryButton(text = button.label, onClick = onBooks)
        }
    }
}
