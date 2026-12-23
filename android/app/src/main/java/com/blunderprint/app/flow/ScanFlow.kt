package com.blunderprint.app.flow

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.FileProvider
import com.blunderprint.app.Core
import com.blunderprint.app.FixView
import com.blunderprint.app.SaveResult
import com.blunderprint.app.ScanView
import com.blunderprint.app.ui.FixScreen
import com.blunderprint.app.ui.PhotoSheet
import com.blunderprint.app.ui.ScanScreen
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File

/** The scan of a book's page: its photo, the page as read, and a diagram to check. */
class ScanFlow(private val app: AppFlow) {
    var page by mutableStateOf<ScanView?>(null)   // null while the photo is read
    var save by mutableStateOf<SaveResult?>(null)
    var fix by mutableStateOf<FixView?>(null)
    var photoSheet by mutableStateOf(false)
    private var photoPage: Int? = null            // the page number that a scan after an exercise's done card sets

    // The page's photo is kept in cacheDir/scans until the page is saved, or the scan is left.
    private val scansDir = File(app.activity.cacheDir, "scans")
    private val photoFile = File(scansDir, "page.jpg")

    /** Asks for the photo of a page; [number] is the page's number when it's known. */
    fun askForPhoto(number: Int?) {
        photoPage = number
        photoSheet = true
    }

    /** Where the camera app writes the photo. */
    fun photoTarget(): Uri {
        scansDir.mkdirs()
        return FileProvider.getUriForFile(app.activity, "${app.activity.packageName}.scans", photoFile)
    }

    /** A photo from the gallery is copied to where the camera's would be, then read. */
    suspend fun readChosen(uri: Uri) {
        val copied = withContext(Dispatchers.IO) {
            runCatching {
                scansDir.mkdirs()
                val input = app.activity.contentResolver.openInputStream(uri)
                input?.use { stream -> photoFile.outputStream().use { output -> stream.copyTo(output) } }
            }.isSuccess && photoFile.isFile
        }
        if (copied) readPage()
    }

    /** Reads the photo on the analysis thread, then shows the page. */
    suspend fun readPage() {
        app.exercises.view = null
        fix = null
        save = null
        page = null
        app.screen = Screen.SCAN
        Core.scanRead(photoFile.absolutePath)
        val number = photoPage
        photoPage = null
        page = if (number == null) Core.scanView() else Core.scanSet("page", number)
    }

    suspend fun openFix(n: Int) {
        fix = Core.scanDiagram(n)
        app.screen = Screen.FIX
    }

    /** "Check" (and "Check by hand"): the first diagram to look at, or the first one. */
    suspend fun checkDiagrams() {
        val view = page ?: return
        val n = view.diagrams.firstOrNull { it.status == "check" || it.status == "impossible" }?.n
            ?: view.diagrams.firstOrNull()?.n
            ?: return
        openFix(n)
    }

    /** The check's next step: the next square or diagram, or back to the page when the page is checked. */
    suspend fun nextFix() {
        val next = Core.scanNext()
        if (next.next?.id == "done") {
            backToPage()
        } else {
            fix = next
        }
    }

    /** Back from a diagram's check to the read page, as it is now. */
    suspend fun backToPage() {
        fix = null
        page = Core.scanView()
        app.screen = Screen.SCAN
    }

    /**
     * Saves the read page: at once when it's new, or with [replace] over the page already in its book. A save the core
     * refuses (its problem: no book, no page number, a diagram to check) shows those words on the page.
     */
    suspend fun savePage(replace: Boolean) {
        val result = Core.scanSave(replace)
        save = result
        if (result.saved) {
            deletePhotos()
            app.answered()
        } else if (result.problem.isNotEmpty()) {
            page = Core.scanView()
        }
    }

    /** Leaves the scan: the read page is dropped, and the Books show. */
    suspend fun leave() {
        Core.scanCancel()
        end()
        app.screen = Screen.BOOKS
    }

    /** Drops the read page and its photo. */
    fun end() {
        page = null
        save = null
        fix = null
        deletePhotos()
    }

    private fun deletePhotos() {
        scansDir.listFiles()?.forEach { it.delete() }
    }
}

@Composable
fun ScanScreens(app: AppFlow) {
    val scan = app.scan
    when (app.screen) {
        Screen.SCAN -> ScanScreen(
            view = scan.page,
            save = scan.save,
            onBack = { app.back() },
            onError = { id ->
                when (id) {
                    "check" -> app.launch { scan.checkDiagrams() }
                    "cancel" -> app.launch { scan.leave() }
                    else -> scan.photoSheet = true
                }
            },
            onRetake = { scan.photoSheet = true },
            onDiagram = { n -> app.launch { scan.openFix(n) } },
            onBook = { uid -> app.launch { scan.page = Core.scanSet("book_uid", uid) } },
            onNewBook = { name -> app.launch { scan.page = Core.scanSet("new_book", name) } },
            onPage = { page -> app.launch { scan.page = Core.scanSet("page", page) } },
            onTask = { id -> app.launch { scan.page = Core.scanSet("task", id) } },
            onTaskText = { text -> app.launch { scan.page = Core.scanSet("task_text", text) } },
            onPrimary = { id -> app.launch { if (id == "check") scan.checkDiagrams() else scan.savePage(false) } },
            onReplace = { app.launch { scan.savePage(true) } },
            onKeep = { scan.save = null },
            onSolve = { app.launch { app.exercises.open(scan.save?.pageUid.orEmpty()) } },
            onLater = {
                scan.end()
                app.screen = Screen.BOOKS
            },
        )
        Screen.FIX -> FixScreen(
            view = scan.fix,
            onBack = { app.back() },
            onSquare = { square -> app.launch { scan.fix = Core.scanSquare(square) } },
            onPiece = { id -> app.launch { scan.fix = Core.scanPiece(id) } },
            onTurn = { colour -> app.launch { scan.fix = Core.scanTurn(scan.fix?.n ?: 0, colour) } },
            onLeave = { app.launch { scan.fix = Core.scanLeave(scan.fix?.n ?: 0) } },
            onNext = { app.launch { scan.nextFix() } },
        )
        else -> Unit
    }
}

/** The sheet that asks for a page's photo, from the camera app or the gallery. Always in the app: the photo returns here. */
@Composable
fun ScanPhotos(app: AppFlow) {
    val scan = app.scan
    val takePhoto = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { taken ->
        if (taken) app.launch { scan.readPage() }
    }
    val choosePhoto = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) app.launch { scan.readChosen(uri) }
    }
    if (scan.photoSheet) {
        PhotoSheet(
            onTake = {
                scan.photoSheet = false
                takePhoto.launch(scan.photoTarget())
            },
            onChoose = {
                scan.photoSheet = false
                choosePhoto.launch("image/*")
            },
            onDismiss = { scan.photoSheet = false },
        )
    }
}
