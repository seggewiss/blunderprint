package com.blunderprint.app.flow

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.blunderprint.app.BookView
import com.blunderprint.app.BooksView
import com.blunderprint.app.Core
import com.blunderprint.app.ui.BookScreen
import com.blunderprint.app.ui.BooksScreen

/** The books you scanned pages of, and an open book. The scan is in [ScanFlow], solving in [ExerciseFlow]. */
class BooksFlow(private val app: AppFlow) {
    var list by mutableStateOf<BooksView?>(null)
    var book by mutableStateOf<BookView?>(null)

    suspend fun open(uid: String) {
        book = Core.bookOpen(uid)
        app.screen = Screen.BOOK
    }

    suspend fun rename(name: String) {
        book = Core.bookRename(book?.uid.orEmpty(), name)
        app.answered()
    }

    suspend fun delete() {
        list = Core.bookDelete(book?.uid.orEmpty())
        book = null
        app.answered()
        app.screen = Screen.BOOKS
    }
}

@Composable
fun BooksScreens(app: AppFlow) {
    val books = app.books
    when (app.screen) {
        Screen.BOOKS -> BooksScreen(
            view = books.list,
            onBack = { app.back() },
            onScan = { app.scan.askForPhoto(null) },
            onRedo = { app.launch { app.train.openDrill("book") } },
            onOpen = { uid -> app.launch { books.open(uid) } },
        )
        Screen.BOOK -> BookScreen(
            view = books.book,
            onBack = { app.back() },
            onOpenPage = { uid -> app.launch { app.exercises.open(uid) } },
            onRename = { name -> app.launch { books.rename(name) } },
            onDelete = { app.launch { books.delete() } },
        )
        else -> Unit
    }
}
