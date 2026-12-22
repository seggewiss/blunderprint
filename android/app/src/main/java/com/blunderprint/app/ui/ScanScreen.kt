package com.blunderprint.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.SaveResult
import com.blunderprint.app.ScanDiagram
import com.blunderprint.app.ScanView

/**
 * The scanned page. While the photo reads, [view] is null and "Reading the page…" shows. A read page shows its
 * diagrams (a tap on one is [onDiagram] with its number), the book and the page number, what the page asks, and the
 * buttons: [onError] gets the id of an error's button, [onPrimary] the id of the primary button ("check" or "save").
 *
 * [save] is the last save's answer. Saved, it shows the saved card ([onSolve], [onLater]); when the page is already in
 * its book, the Replace dialog ([onReplace], or [onKeep] to keep the book as it is).
 */
@Composable
fun ScanScreen(
    view: ScanView?,
    save: SaveResult?,
    onBack: () -> Unit,
    onError: (String) -> Unit,
    onRetake: () -> Unit,
    onDiagram: (Int) -> Unit,
    onBook: (String) -> Unit,
    onNewBook: (String) -> Unit,
    onPage: (Int?) -> Unit,
    onTask: (String) -> Unit,
    onTaskText: (String) -> Unit,
    onPrimary: (String) -> Unit,
    onReplace: () -> Unit,
    onKeep: () -> Unit,
    onSolve: () -> Unit,
    onLater: () -> Unit,
) {
    // The saved card has its own title ("Page 14 saved: 12 exercises"); otherwise the read page's ("12 diagrams found").
    val saved = save?.takeIf { it.saved }
    Column(Modifier.fillMaxSize().safeDrawingPadding()) {
        BackBar(
            title = saved?.title ?: view?.title?.takeIf { it.isNotEmpty() } ?: "Scan a page",
            backLabel = "Back to Books",
            onBack = onBack,
        )
        Column(
            Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(start = 16.dp, end = 16.dp, bottom = 16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            if (view == null) {
                Box(Modifier.fillMaxWidth().padding(top = 48.dp), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(color = ProgressColor)
                }
                Text("Reading the page…", fontSize = 15.sp, color = Text2Color)
            } else if (save != null && save.saved) {
                Card {
                    Text(save.title, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
                    Text(save.text, fontSize = 14.sp, color = Text2Color)
                }
                save.buttons.forEach { button ->
                    if (button.id == "solve") {
                        PrimaryButton(text = button.label, onClick = onSolve)
                    } else {
                        SecondaryButton(text = button.label, onClick = onLater)
                    }
                }
            } else {
                ScanBody(
                    view = view,
                    onError = onError,
                    onRetake = onRetake,
                    onDiagram = onDiagram,
                    onBook = onBook,
                    onNewBook = onNewBook,
                    onPage = onPage,
                    onTask = onTask,
                    onTaskText = onTaskText,
                    onPrimary = onPrimary,
                )
            }
        }
    }

    val exists = save?.takeIf { !it.saved }?.exists
    if (exists != null) {
        AlertDialog(
            onDismissRequest = onKeep,
            containerColor = SurfaceColor,
            titleContentColor = TextColor,
            textContentColor = Text2Color,
            title = { Text(exists.title, fontWeight = FontWeight.Bold) },
            text = { Text(exists.text, fontSize = 15.sp) },
            confirmButton = {
                TextButton(onClick = onReplace) {
                    Text(exists.replace, color = AccentTextColor)
                }
            },
            dismissButton = {
                TextButton(onClick = onKeep) {
                    Text(exists.cancel, color = TextColor)
                }
            },
        )
    }
}

/** The read page: its failure or error, its reading, the diagrams, the book, the page number, the task and the buttons. */
@Composable
private fun ScanBody(
    view: ScanView,
    onError: (String) -> Unit,
    onRetake: () -> Unit,
    onDiagram: (Int) -> Unit,
    onBook: (String) -> Unit,
    onNewBook: (String) -> Unit,
    onPage: (Int?) -> Unit,
    onTask: (String) -> Unit,
    onTaskText: (String) -> Unit,
    onPrimary: (String) -> Unit,
) {
    // The typed words stay in the fields; the core's view is sent with each change.
    var newBook by remember { mutableStateOf(view.newBook) }
    var pageText by remember { mutableStateOf(view.page?.toString().orEmpty()) }
    var taskText by remember { mutableStateOf(view.taskText) }

    view.failure?.let { failure ->
        Text(failure.text, fontSize = 14.sp, color = CriticalTextColor)
    }
    view.error?.let { error ->
        Card {
            Text(error.title, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
            Text(error.text, fontSize = 14.sp, color = Text2Color)
        }
        error.buttons.forEach { button ->
            if (button.id == "check") {
                PrimaryButton(text = button.label, onClick = { onError(button.id) })
            } else {
                SecondaryButton(text = button.label, onClick = { onError(button.id) })
            }
        }
    }
    if (view.state == "none") return

    if (view.text.isNotEmpty()) {
        Text(view.text, fontSize = 14.sp, color = Text2Color)
    }
    if (view.diagrams.isNotEmpty()) {
        DiagramGrid(diagrams = view.diagrams, onDiagram = onDiagram)
    }
    if (view.turnLine.isNotEmpty()) {
        Text(view.turnLine, fontSize = 14.sp, color = TextColor)
    }

    SectionLabel("Book")
    Row(
        Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        view.books.forEach { book ->
            Chip(label = book.name, selected = view.bookUid == book.uid, onClick = { onBook(book.uid) })
        }
        Chip(label = "New book", selected = view.bookUid.isEmpty(), onClick = { onBook("") })
    }
    if (view.bookUid.isEmpty()) {
        OutlinedTextField(
            value = newBook,
            onValueChange = { typed ->
                newBook = typed
                onNewBook(typed)
            },
            label = { Text("Book name") },
            singleLine = true,
            colors = fieldColors(),
            modifier = Modifier.fillMaxWidth(),
        )
    }

    SectionLabel("Page")
    OutlinedTextField(
        value = pageText,
        onValueChange = { typed ->
            pageText = typed.filter { it.isDigit() }.take(4)
            onPage(pageText.toIntOrNull())
        },
        placeholder = { Text("Page") },
        singleLine = true,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
        colors = fieldColors(),
        modifier = Modifier.fillMaxWidth(),
    )

    SectionLabel("This page asks")
    view.tasks.forEach { task ->
        val chosen = task.id == view.task
        Card(
            modifier = Modifier.clickable(role = Role.RadioButton) { onTask(task.id) },
            background = if (chosen) AccentSoftColor else SurfaceColor,
            border = if (chosen) AccentLineColor else LineColor,
        ) {
            Text(task.title, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = TextColor)
            Text(task.text, fontSize = 13.sp, color = Text2Color)
        }
    }
    OutlinedTextField(
        value = taskText,
        onValueChange = { typed ->
            taskText = typed
            onTaskText(typed)
        },
        label = { Text("The book's task (shown after your answer)") },
        singleLine = true,
        colors = fieldColors(),
        modifier = Modifier.fillMaxWidth(),
    )

    if (view.problem.isNotEmpty()) {
        Text(view.problem, fontSize = 14.sp, color = CriticalTextColor)
    }
    SecondaryButton(text = view.retake, onClick = onRetake)
    view.primary?.let { primary ->
        PrimaryButton(text = primary.label, onClick = { onPrimary(primary.id) })
    }
}

/** The diagrams of the page, three to a row: each a small board, with its border by status and its number under it. */
@Composable
private fun DiagramGrid(diagrams: List<ScanDiagram>, onDiagram: (Int) -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        diagrams.chunked(3).forEach { row ->
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                row.forEach { diagram ->
                    DiagramCell(diagram = diagram, onClick = { onDiagram(diagram.n) }, modifier = Modifier.weight(1f))
                }
                repeat(3 - row.size) { Spacer(Modifier.weight(1f)) }
            }
        }
    }
}

/** One diagram: green when read, orange to check (or impossible), grey when left out. A tap opens its check. */
@Composable
private fun DiagramCell(diagram: ScanDiagram, onClick: () -> Unit, modifier: Modifier) {
    val shape = RoundedCornerShape(8.dp)
    val edge = when (diagram.status) {
        "read" -> GoodTextColor
        "check", "impossible" -> WarningTextColor
        else -> BorderColor
    }
    Column(
        modifier
            .clip(shape)
            .background(SurfaceColor, shape)
            .border(2.dp, edge, shape)
            .clickable(role = Role.Button, onClick = onClick)
            .padding(6.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        diagram.board?.let { board ->
            ChessBoard(board = board, onMove = {}, interactive = false)
        }
        Text("${diagram.n}", fontSize = 12.sp, color = Text2Color)
    }
}

/** A chip of the book choice: accent when it is the one chosen. */
@Composable
private fun Chip(label: String, selected: Boolean, onClick: () -> Unit) {
    val shape = RoundedCornerShape(16.dp)
    Box(
        Modifier
            .defaultMinSize(minHeight = 40.dp)
            .clip(shape)
            .background(if (selected) AccentChipColor else SurfaceColor, shape)
            .border(1.dp, if (selected) AccentLineColor else BorderColor, shape)
            .clickable(role = Role.Button, onClick = onClick)
            .padding(horizontal = 14.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            label,
            fontSize = 14.sp,
            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
            color = TextColor,
        )
    }
}

/** The choice of a photo for the scan: the camera app, or a picture from the gallery. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PhotoSheet(onTake: () -> Unit, onChoose: () -> Unit, onDismiss: () -> Unit) {
    ModalBottomSheet(onDismissRequest = onDismiss, containerColor = SurfaceColor) {
        Column(Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, bottom = 20.dp)) {
            SheetRow(label = "Take a photo", onClick = onTake)
            SheetRow(label = "Choose a photo", onClick = onChoose)
        }
    }
}

/** One row of the photo sheet: a whole-row tap target of 48 dp. */
@Composable
private fun SheetRow(label: String, onClick: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .defaultMinSize(minHeight = 48.dp)
            .clickable(role = Role.Button, onClick = onClick),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(label, fontSize = 15.sp, color = TextColor)
    }
}
