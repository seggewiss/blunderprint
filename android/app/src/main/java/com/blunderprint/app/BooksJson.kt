// Books: the scan of a page, its exercises, and an exercise's setup on the Pegasus (mobile_books.py, mobile_setup.py).
package com.blunderprint.app

import org.json.JSONArray
import org.json.JSONObject

/** A card's words with its button: its title, its text and the button's label. */
data class Prompt(val title: String, val text: String, val button: String)

/** One book of the Books list: its id, its name, and its two lines (the pages, then the counts or "not started"). */
data class BookRow(val uid: String, val name: String, val line1: String, val line2: String)

/** The Books screen: its title, the scan button's label, the empty state or the redo card, and the books. */
data class BooksView(
    val title: String = "",
    val scan: String = "",
    val empty: Prompt? = null,
    val redo: Prompt? = null,
    val books: List<BookRow> = emptyList(),
    val problem: Problem? = null,
)

/** One page of an open book: its id, its title ("Page 14") and its counts line. */
data class BookPage(val uid: String, val title: String, val line: String)

/** The words of a book's delete dialog. */
data class DeleteWords(val title: String, val text: String, val confirm: String, val cancel: String)

/** An open book: its pages, its overflow menu and the words of its delete dialog. */
data class BookView(
    val uid: String = "",
    val name: String = "",
    val pages: List<BookPage> = emptyList(),
    val menu: List<Choice> = emptyList(),
    val delete: DeleteWords? = null,
    val problem: Problem? = null,
)

/** A book a scanned page can go to. */
data class ScanBook(val uid: String, val name: String)

/** One diagram of a read page: its number, its small board, its status ("read", "check", "impossible" or "out") and its turn. */
data class ScanDiagram(val n: Int, val board: Board?, val status: String, val turn: String)

/** A kind of task a page can ask: its id, its title and its explanation. */
data class TaskChoice(val id: String, val title: String, val text: String)

/** The error of a read page: its words and its buttons ("retake", "cancel" or "check"). */
data class ScanError(val title: String, val text: String, val buttons: List<Choice>)

/**
 * A read page. [state] is "read", "none" or "blurry"; [primary] is the button that goes on ("check" or "save"). [problem]
 * is what stops the page from being saved ("" when nothing does). [failure] is an error answer of the core.
 */
data class ScanView(
    val state: String = "",
    val title: String = "",
    val text: String = "",
    val diagrams: List<ScanDiagram> = emptyList(),
    val turnLine: String = "",
    val books: List<ScanBook> = emptyList(),
    val bookUid: String = "",
    val newBook: String = "",
    val page: Int? = null,
    val task: String = "",
    val tasks: List<TaskChoice> = emptyList(),
    val taskText: String = "",
    val error: ScanError? = null,
    val primary: Choice? = null,
    val retake: String = "",
    val problem: String = "",
    val failure: Problem? = null,
)

/**
 * One diagram to check: its number, title and sub-line, its board (the marked square highlighted), the square, the
 * words about it, the palette, the turn and its choices, the problem (null when none), the leave button's label and
 * the next step. [failure] is an error answer of the core.
 */
data class FixView(
    val n: Int = 0,
    val title: String = "",
    val sub: String = "",
    val board: Board? = null,
    val square: String = "",
    val text: String = "",
    val ask: String = "",
    val pieces: List<Choice> = emptyList(),
    val turn: String = "",
    val turns: List<Choice> = emptyList(),
    val problem: Notice? = null,
    val leave: String = "",
    val next: Choice? = null,
    val failure: Problem? = null,
)

/** The Replace dialog of a page that is already in its book: its words. */
data class Exists(val title: String, val text: String, val replace: String, val cancel: String)

/**
 * The answer to saving a page. [saved] is the saved card, with [title], [text], [pageUid] and [buttons]; [exists] is the
 * Replace dialog when the page is already there. [problem] is what stops the save ("" when nothing does).
 */
data class SaveResult(
    val saved: Boolean,
    val exists: Exists?,
    val title: String,
    val text: String,
    val pageUid: String,
    val buttons: List<Choice>,
    val problem: String,
)

/** The verdict of an exercise: its kind, title, its styled [spans] and the book's line ([book]) and grade. */
data class ExerciseResult(
    val kind: String,
    val title: String,
    val spans: Spans,
    val book: String,
    val grade: Spans,
)

/** The mark card of an exercise from another task: its title, the book's task, its text and the Right and Wrong labels. */
data class ExerciseMark(val title: String, val task: String, val text: String, val right: String, val wrong: String)

/** The line of an exercise: its move labels and how many of them are on the board ([pos]). */
data class ExerciseLine(val labels: List<String>, val pos: Int)

/** The page-done card: its words, the next page's number (null when none) and its buttons ("scan" or "books"). */
data class ExerciseDone(val title: String, val text: String, val nextPage: Int?, val buttons: List<Choice>)

/**
 * One exercise, or a position of a page. [kind] is "find", "other" or "positions". [failure] is an error answer of the
 * core.
 */
data class ExerciseView(
    val title: String = "",
    val sub: String = "",
    val board: Board? = null,
    val prompt: String = "",
    val hint: String = "",
    val answered: Boolean = false,
    val kind: String = "",
    val result: ExerciseResult? = null,
    val mark: ExerciseMark? = null,
    val line: ExerciseLine? = null,
    val buttons: List<Choice> = emptyList(),
    val done: ExerciseDone? = null,
    /** The exercise's own id, sent to the core when the exercise is set up on the Pegasus. */
    val uid: String = "",
    val pageUid: String = "",
    val bookUid: String = "",
    val failure: Problem? = null,
)

/** The title, text and button of this object. */
private fun JSONObject.prompt(): Prompt = Prompt(title = optString("title"), text = optString("text"), button = optString("button"))

/** Styled text that the core may send as a list of [style, text] pairs, or as one plain string. */
private fun JSONObject.spansOrText(key: String): Spans = when (val value = opt(key)) {
    is JSONArray -> value.pairs()
    is String -> if (value.isEmpty()) emptyList() else listOf("" to value)
    else -> emptyList()
}

/** The Books screen. An error answer gives its problem and no books. */
internal fun parseBooks(json: String): BooksView {
    val o = JSONObject(json)
    val problem = problemOf(o)
    if (problem != null) return BooksView(problem = problem)
    return BooksView(
        title = o.optString("title"),
        scan = o.optString("scan"),
        empty = o.optJSONObject("empty")?.prompt(),
        redo = o.optJSONObject("redo")?.prompt(),
        books = o.optJSONArray("books").objects().map { b ->
            BookRow(uid = b.optString("uid"), name = b.optString("name"), line1 = b.optString("line1"), line2 = b.optString("line2"))
        },
    )
}

/** An open book. An error answer gives its problem and no pages. */
internal fun parseBook(json: String): BookView {
    val o = JSONObject(json)
    val problem = problemOf(o)
    if (problem != null) return BookView(problem = problem)
    return BookView(
        uid = o.optString("uid"),
        name = o.optString("name"),
        pages = o.optJSONArray("pages").objects().map { p ->
            BookPage(uid = p.optString("uid"), title = p.optString("title"), line = p.optString("line"))
        },
        menu = o.choices("menu"),
        delete = o.optJSONObject("delete")?.let { d ->
            DeleteWords(title = d.optString("title"), text = d.optString("text"), confirm = d.optString("confirm"), cancel = d.optString("cancel"))
        },
    )
}

/** Whether the photo was read (the answer of scan_read). */
internal fun parseScanRead(json: String): Boolean = JSONObject(json).optBoolean("ok")

/** A read page. An error answer gives its failure and an empty page. */
internal fun parseScanView(json: String): ScanView {
    val o = JSONObject(json)
    // The scan view's own "error" is an object (the blurry or no-diagram box); only a string one is a failed call.
    if (o.opt("error") is String) return ScanView(failure = problemOf(o))
    return ScanView(
        state = o.optString("state"),
        title = o.optString("title"),
        text = o.optString("text"),
        diagrams = o.optJSONArray("diagrams").objects().map { d ->
            ScanDiagram(n = d.optInt("n"), board = d.board(), status = d.optString("status"), turn = d.optString("turn"))
        },
        turnLine = o.optString("turn_line"),
        books = o.optJSONArray("books").objects().map { b -> ScanBook(uid = b.optString("uid"), name = b.optString("name")) },
        bookUid = o.optString("book_uid"),
        newBook = o.optString("new_book"),
        page = o.optIntOrNull("page"),
        task = o.optString("task"),
        tasks = o.optJSONArray("tasks").objects().map { t ->
            TaskChoice(id = t.optString("id"), title = t.optString("title"), text = t.optString("text"))
        },
        taskText = o.optString("task_text"),
        error = o.optJSONObject("error")?.let { e -> ScanError(title = e.optString("title"), text = e.optString("text"), buttons = e.choices("buttons")) },
        primary = o.optJSONObject("primary")?.let { p -> Choice(id = p.optString("id"), label = p.optString("label")) },
        retake = o.optString("retake"),
        problem = o.optString("problem"),
    )
}

/** A diagram to check. An error answer gives its failure and an empty view. */
internal fun parseFix(json: String): FixView {
    val o = JSONObject(json)
    val problem = problemOf(o)
    if (problem != null) return FixView(failure = problem)
    return FixView(
        n = o.optInt("n"),
        title = o.optString("title"),
        sub = o.optString("sub"),
        board = o.board(),
        square = o.optString("square"),
        text = o.optString("text"),
        ask = o.optString("ask"),
        pieces = o.choices("pieces"),
        turn = o.optString("turn"),
        turns = o.choices("turns"),
        problem = o.notice("problem"),
        leave = o.optString("leave"),
        next = o.optJSONObject("next")?.let { n -> Choice(id = n.optString("id"), label = n.optString("label")) },
    )
}

/** The answer to saving a page. An error answer gives its text as the problem. */
internal fun parseSave(json: String): SaveResult {
    val o = JSONObject(json)
    val problem = problemOf(o)
    if (problem != null) {
        return SaveResult(saved = false, exists = null, title = "", text = "", pageUid = "", buttons = emptyList(), problem = problem.text)
    }
    return SaveResult(
        saved = o.optBoolean("saved"),
        exists = o.optJSONObject("exists")?.let { e ->
            Exists(title = e.optString("title"), text = e.optString("text"), replace = e.optString("replace"), cancel = e.optString("cancel"))
        },
        title = o.optString("title"),
        text = o.optString("text"),
        pageUid = o.optString("page_uid"),
        buttons = o.choices("buttons"),
        problem = o.optString("problem"),
    )
}

/** An exercise or a position. An error answer gives its failure and an empty view. */
internal fun parseExercise(json: String): ExerciseView {
    val o = JSONObject(json)
    // A failed call has no view; a view whose one action failed (a move that isn't legal) keeps it, with the words.
    if (o.has("error") && !o.has("board")) return ExerciseView(failure = problemOf(o))
    val actionError = o.optString("error").takeIf { o.has("error") && it.isNotEmpty() }
    return ExerciseView(
        failure = actionError?.let { Problem("error", it) },
        title = o.optString("title"),
        sub = o.optString("sub"),
        board = o.board(),
        prompt = o.optString("prompt"),
        hint = o.optString("hint"),
        answered = o.optBoolean("answered"),
        kind = o.optString("kind"),
        result = o.optJSONObject("result")?.let { r ->
            ExerciseResult(
                kind = r.optString("kind"),
                title = r.optString("title"),
                spans = r.spansOrText("spans"),
                book = r.optString("book"),
                grade = r.spansOrText("grade"),
            )
        },
        mark = o.optJSONObject("mark")?.let { m ->
            ExerciseMark(title = m.optString("title"), task = m.optString("task"), text = m.optString("text"), right = m.optString("right"), wrong = m.optString("wrong"))
        },
        line = o.optJSONObject("line")?.let { l -> ExerciseLine(labels = l.optJSONArray("labels").strings(), pos = l.optInt("pos")) },
        buttons = o.choices("buttons"),
        done = o.optJSONObject("done")?.let { d ->
            ExerciseDone(title = d.optString("title"), text = d.optString("text"), nextPage = d.optIntOrNull("next_page"), buttons = d.choices("buttons"))
        },
        uid = o.optString("uid"),
        pageUid = o.optString("page_uid"),
        bookUid = o.optString("book_uid"),
    )
}

/** One step of the setup: its words, whether it is done, and whether it is the current one. */
data class SetupStep(val text: String, val done: Boolean, val current: Boolean)

/**
 * The setup of an exercise's position on the Pegasus. [steps] are the groups of pieces with their ticks, [current] the
 * step's words and [wrong] the box of a square that must stay empty. [buttons] have the ids "all" and "screen". [done]
 * is set when the position stands. [leds] are the lights to write. [problem] is set when the call failed.
 */
data class SetupView(
    val title: String = "",
    val sub: String = "",
    val steps: List<SetupStep> = emptyList(),
    val current: Notice? = null,
    val wrong: Notice? = null,
    val note: String = "",
    val buttons: List<Choice> = emptyList(),
    val done: Notice? = null,
    val leds: String = "",
    val noBoard: NoBoard? = null,
    val problem: Problem? = null,
)

/** The setup of an exercise's position on the Pegasus. */
internal fun parseSetup(json: String): SetupView {
    val o = JSONObject(json)
    return SetupView(
        title = o.optString("title"),
        sub = o.optString("sub"),
        steps = o.optJSONArray("steps").objects().map { s ->
            SetupStep(text = s.optString("text"), done = s.optBoolean("done"), current = s.optBoolean("current"))
        },
        current = o.notice("current"),
        wrong = o.notice("wrong"),
        note = o.optString("note"),
        buttons = o.choices("buttons"),
        done = o.notice("done"),
        leds = o.optString("leds"),
        noBoard = o.noBoard(),
        problem = o.failedCall(),
    )
}
