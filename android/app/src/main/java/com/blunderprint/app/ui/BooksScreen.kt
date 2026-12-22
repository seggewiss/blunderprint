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
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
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
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.BookView
import com.blunderprint.app.BooksView
import com.blunderprint.app.Choice
import com.blunderprint.app.R

/**
 * The Books place: the redo card when cards are due, the scan button (or the empty state's own button), and the books
 * with their counts. A tap on a book ([onOpen] with its id) opens it. [view] is null while it loads.
 */
@Composable
fun BooksScreen(
    view: BooksView?,
    onBack: () -> Unit,
    onScan: () -> Unit,
    onRedo: () -> Unit,
    onOpen: (String) -> Unit,
) {
    Column(Modifier.fillMaxSize().safeDrawingPadding()) {
        BackBar(title = view?.title.orEmpty(), backLabel = "Back to Train", onBack = onBack)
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
            } else {
                view.problem?.let { problem ->
                    Card { Text(problem.text, fontSize = 14.sp, color = CriticalTextColor) }
                }
                view.redo?.let { redo ->
                    Card {
                        Text(redo.title, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
                        Text(redo.text, fontSize = 14.sp, color = Text2Color)
                        PrimaryButton(text = redo.button, onClick = onRedo)
                    }
                }
                if (view.empty == null) {
                    PrimaryButton(text = view.scan, onClick = onScan)
                }
                view.empty?.let { empty ->
                    Card {
                        Text(empty.title, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
                        Text(empty.text, fontSize = 14.sp, color = Text2Color)
                        PrimaryButton(text = empty.button, onClick = onScan)
                    }
                }
                view.books.forEach { row ->
                    Card(modifier = Modifier.clickable(role = Role.Button) { onOpen(row.uid) }) {
                        Text(row.name, fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = TextColor)
                        Text(row.line1, fontSize = 13.sp, color = Text2Color)
                        Text(row.line2, fontSize = 13.sp, color = Text2Color)
                    }
                }
            }
        }
    }
}

/**
 * One book: its pages with their counts (a tap on a page ([onOpenPage] with its id) opens its first open exercise),
 * and the overflow menu. Rename asks for the name in a dialog ([onRename] gets it); Delete asks with the core's
 * words ([onDelete]). [view] is null while the book loads.
 */
@Composable
fun BookScreen(
    view: BookView?,
    onBack: () -> Unit,
    onOpenPage: (String) -> Unit,
    onRename: (String) -> Unit,
    onDelete: () -> Unit,
) {
    var renaming by remember { mutableStateOf(false) }
    var deleting by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxSize().safeDrawingPadding()) {
        BookTop(
            title = view?.name.orEmpty(),
            menu = view?.menu.orEmpty(),
            onBack = onBack,
            onMenu = { id ->
                when (id) {
                    "rename" -> { renaming = true }
                    "delete" -> { deleting = true }
                    else -> Unit
                }
            },
        )
        if (view == null) {
            Box(Modifier.fillMaxWidth().padding(top = 48.dp), contentAlignment = Alignment.Center) {
                CircularProgressIndicator(color = ProgressColor)
            }
        } else {
            Column(
                Modifier
                    .weight(1f)
                    .verticalScroll(rememberScrollState())
                    .padding(start = 16.dp, end = 16.dp, bottom = 16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                view.problem?.let { problem ->
                    Card { Text(problem.text, fontSize = 14.sp, color = CriticalTextColor) }
                }
                view.pages.forEach { page ->
                    Card(modifier = Modifier.clickable(role = Role.Button) { onOpenPage(page.uid) }) {
                        Text(page.title, fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = TextColor)
                        Text(page.line, fontSize = 13.sp, color = Text2Color)
                    }
                }
            }
        }
    }

    if (renaming && view != null) {
        RenameDialog(
            name = view.name,
            title = view.menu.firstOrNull { it.id == "rename" }?.label.orEmpty(),
            onRename = { name ->
                renaming = false
                onRename(name)
            },
            onDismiss = { renaming = false },
        )
    }
    val words = view?.delete
    if (deleting && words != null) {
        ConfirmDialog(
            title = words.title,
            text = words.text,
            confirm = words.confirm,
            onConfirm = {
                deleting = false
                onDelete()
            },
            onDismiss = { deleting = false },
            dismiss = words.cancel,
        )
    }
}

/** The top bar of a book: the back arrow, the book's name and the overflow menu ([menu]; [onMenu] gets its id). */
@Composable
private fun BookTop(title: String, menu: List<Choice>, onBack: () -> Unit, onMenu: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        IconButton(onClick = onBack, modifier = Modifier.size(44.dp)) {
            Icon(painter = painterResource(R.drawable.ic_back), contentDescription = "Back to Books", tint = TextColor)
        }
        Text(
            title,
            fontSize = 17.sp,
            fontWeight = FontWeight.Bold,
            color = TextColor,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.weight(1f).padding(start = 4.dp),
        )
        if (menu.isNotEmpty()) {
            Box {
                IconButton(onClick = { open = true }, modifier = Modifier.size(44.dp)) {
                    Icon(painter = painterResource(R.drawable.ic_more), contentDescription = "Menu", tint = TextColor)
                }
                DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
                    menu.forEach { item ->
                        DropdownMenuItem(
                            text = { Text(item.label, fontSize = 15.sp) },
                            onClick = {
                                open = false
                                onMenu(item.id)
                            },
                        )
                    }
                }
            }
        }
    }
}

/** The rename dialog: the book's name in a text field, saved with [onRename] (trimmed) when it isn't blank. */
@Composable
private fun RenameDialog(name: String, title: String, onRename: (String) -> Unit, onDismiss: () -> Unit) {
    var typed by remember { mutableStateOf(name) }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = SurfaceColor,
        titleContentColor = TextColor,
        title = { Text(title, fontWeight = FontWeight.Bold) },
        text = {
            OutlinedTextField(
                value = typed,
                onValueChange = { typed = it },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true,
                placeholder = { Text("Book name", color = Text2Color) },
                colors = fieldColors(),
            )
        },
        confirmButton = {
            TextButton(onClick = { onRename(typed.trim()) }, enabled = typed.isNotBlank()) {
                Text("Save", color = if (typed.isNotBlank()) AccentTextColor else Text2Color)
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text("Cancel", color = TextColor)
            }
        },
    )
}
