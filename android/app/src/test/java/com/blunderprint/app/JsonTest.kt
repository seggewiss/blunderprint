package com.blunderprint.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Parses literal answers the way the phone receives them from the Python core. */
class JsonTest {
    @Test
    fun todayWithTwoTasks() {
        val today = parseToday(
            """{"date": "Mon 21 Dec", "hero_title": "Ready to train", "hero_line": "8 drill cards and 5 puzzles",
                "due": 8, "games_line": "1 game",
                "tasks": [{"id": 1, "title": "Forks", "minutes": 10, "done": false},
                          {"id": 2, "title": "Pins", "minutes": 10, "done": true}],
                "rest_day": "", "week_line": "40 of 120 min", "week_minutes": 40, "week_goal": 120,
                "focus_title": "Forks", "focus_text": "Look for the knight check."}"""
        )
        assertNull(today.problem)
        assertEquals("Mon 21 Dec", today.date)
        assertEquals("Ready to train", today.heroTitle)
        assertEquals(8, today.due)
        assertEquals(2, today.tasks.size)
        assertEquals(PlanTask(1, "Forks", 10, false), today.tasks[0])
        assertEquals(PlanTask(2, "Pins", 10, true), today.tasks[1])
        assertEquals(40, today.weekMinutes)
        assertEquals(120, today.weekGoal)
    }

    @Test
    fun todayWithAPickAndATaskThatStartsSomething() {
        val today = parseToday(
            """{"tasks": [{"id": 3, "title": "Daily game (15+10)", "minutes": 30, "done": false, "line": "15+10 or longer.",
                           "action": {"kind": "play", "label": "Play", "game_id": 0}},
                          {"id": 4, "title": "Endgame", "minutes": 20, "done": false, "line": "", "action": null}],
                "pick": {"kind": "playout", "title": "Play it out", "line": "Win it this time.", "minutes_text": "10 min",
                         "button": "Start", "game_id": 27, "done": false}}"""
        )
        assertEquals(TaskAction("play", "Play", 0), today.tasks[0].action)
        assertEquals("15+10 or longer.", today.tasks[0].line)
        assertNull(today.tasks[1].action)
        assertEquals(DayPick("playout", "Play it out", "Win it this time.", "10 min", "Start", 27, false), today.pick)
        assertNull(parseToday("""{"pick": null}""").pick)
        val plan = parsePlan("""{"daily": {"title": "A 15+10 game every day", "text": "Adds it.", "on": true}}""")
        assertEquals(DailyGame("A 15+10 game every day", "Adds it.", true), plan.daily)
        assertNull(parsePlan("{}").daily)
    }

    @Test
    fun screenKeepsRowOrder() {
        val screen = parseScreen(
            """{"badge": "Connected", "style": "badgeGood", "text": "Synced", "button": "Sync now",
                "rows": [["Backend", "example.workers.dev, in your Cloudflare account"],
                         ["Today", "Synced 5 minutes ago"],
                         ["New games", "None waiting"]],
                "library": "Your library: 19 games, 67 drill cards",
                "devices": [{"id": "d1", "name": "Nothing Phone (3)", "you": true, "line": "This phone"}]}"""
        )
        assertNull(screen.problem)
        assertEquals(listOf("Backend", "Today", "New games"), screen.rows.map { it.first })
        assertEquals("None waiting", screen.rows[2].second)
        assertEquals(1, screen.devices.size)
        assertTrue(screen.devices[0].you)
    }

    @Test
    fun errorAnswerGivesProblemAndEmptyFields() {
        val screen = parseScreen("""{"error": "not_ours", "text": "This library is not yours."}""")
        assertEquals(Problem("not_ours", "This library is not yours."), screen.problem)
        assertEquals("", screen.badge)
        assertTrue(screen.rows.isEmpty())
        assertTrue(screen.devices.isEmpty())

        val today = parseToday("""{"error": "error", "text": "Something broke."}""")
        assertEquals(Problem("error", "Something broke."), today.problem)
        assertTrue(today.tasks.isEmpty())
        assertEquals(0, today.weekMinutes)
    }

    @Test
    fun joinAnswerWithoutComplete() {
        val join = parseJoin("""{"ok": true, "complete": false}""")
        assertTrue(join.ok)
        assertFalse(join.complete)
        assertNull(join.problem)
    }

    @Test
    fun drillCardWithBoardAndNullLastMove() {
        val drill = parseDrill(
            """{"top": "Train 10 min · card 3 of 8 · about 4 min left", "session": true, "state": "card",
                "board": {"svg": "<svg/>", "fen": "8/8/8/8/8/8/8/8 w - - 0 1", "flip": true,
                          "legal": ["e7e5", "g8f6"], "promotion": "ask"},
                "turn": {"color": "black", "text": "Black to play", "last": null},
                "next_label": "Next card", "wrong": [{"id": "not_human", "title": "Not a human move", "text": "Takes it out."}],
                "then": "continue", "delay_ms": 800}"""
        )
        assertEquals("card", drill.state)
        assertTrue(drill.session)
        val board = drill.board!!
        assertEquals(listOf("e7e5", "g8f6"), board.legal)
        assertTrue(board.flip)
        assertEquals("ask", board.promotion)
        val turn = drill.turn!!
        assertNull(turn.last)
        assertEquals("Black to play", turn.text)
        assertEquals("not_human", drill.wrong[0].id)
        assertTrue(drill.thenContinue)
        assertEquals(800L, drill.delayMs)
        assertNull(drill.error)
    }

    @Test
    fun lockedDrillCardHasVerdictSpansSolutionAndCategory() {
        val drill = parseDrill(
            """{"top": "Drill", "session": false, "state": "locked", "board": null,
                "result": {"kind": "sound", "title": "Sound, not the best: 5...Nxd5",
                           "note": "It gives nothing away.", "grade": [["", "Counted as "], ["good b", "Good"]]},
                "solution": {"title": "The move: 5...Na5", "reason": "Na5 attacks.", "moves": ["5... Na5", "6. Bb5+"],
                             "at": 1, "yours": true, "showing": "yours"},
                "category": {"pill": "Allowed a tactic", "detail": "vs opponent", "line": [["", "In the game"], ["b", "5...Nxd5"]]},
                "next_label": "Next card", "toast": "Skipped: counted as missed, back tomorrow.", "undo": true}"""
        )
        val result = drill.result!!
        val solution = drill.solution!!
        val category = drill.category!!
        assertEquals("sound", result.kind)
        assertEquals(Pair("good b", "Good"), result.grade[1])
        assertEquals(listOf("5... Na5", "6. Bb5+"), solution.moves)
        assertEquals(1, solution.at)
        assertTrue(solution.yours)
        assertEquals("yours", solution.showing)
        assertEquals("Allowed a tactic", category.pill)
        assertEquals(Pair("b", "5...Nxd5"), category.line[1])
        assertEquals("Skipped: counted as missed, back tomorrow.", drill.toast)
        assertTrue(drill.undo)
    }

    @Test
    fun viewErrorAndWholeAnswerErrorAreBothErrors() {
        val viewError = parseDrill(
            """{"top": "Drill", "state": "card", "error": "Couldn't check the move: Stockfish stopped."}"""
        )
        assertEquals("Couldn't check the move: Stockfish stopped.", viewError.error)
        assertEquals("card", viewError.state)

        val answerError = parseDrill("""{"error": "error", "text": "Something went wrong: x", "message": "x"}""")
        assertEquals("Something went wrong: x", answerError.error)
        assertNull(answerError.board)
    }

    @Test
    fun emptyStateAndSessionEndToPuzzles() {
        val empty = parseDrill(
            """{"top": "Drill", "state": "empty", "empty": {"title": "No cards due. Well done.", "text": "New cards come."},
                "include_all": true}"""
        )
        assertEquals("No cards due. Well done.", empty.empty!!.title)
        assertTrue(empty.includeAll)

        val next = parseDrill("""{"next": "puzzles", "summary": "8 cards, 6 solved", "logged": "14 min of drill logged."}""")
        assertEquals("puzzles", next.next)
        assertEquals("8 cards, 6 solved", next.summary)
        assertEquals("14 min of drill logged.", next.logged)
    }

    @Test
    fun trainMenuAndPuzzlesSetup() {
        val menu = parseTrainMenu(
            """{"drill_line": "14 due today", "puzzles_line": "Lichess puzzles · this week's focus: Mate in 3",
                "endgames_line": "K+R vs K: 1 of 3 clean in a row", "waiting_line": "2 cards wait for your PC."}"""
        )
        assertEquals("14 due today", menu.drillLine)
        assertEquals("2 cards wait for your PC.", menu.waitingLine)

        val setup = parsePuzzlesSetup(
            """{"account": "Not connected to Lichess on this phone.",
                "themes": [["", "This week's focus: Mate in 3"], ["mate", "Mate"]],
                "difficulties": [["normal", "Normal"], ["easier", "Easier"]], "difficulty": "normal",
                "difficulty_note": "Relative to 1500.", "prompt": "Choose a theme and press Start puzzles."}"""
        )
        assertEquals(Pair("", "This week's focus: Mate in 3"), setup.themes[0])
        assertEquals(Pair("mate", "Mate"), setup.themes[1])
        assertEquals("normal", setup.difficulty)
    }

    @Test
    fun puzzleDoneGivesSessionWords() {
        val done = parsePuzzle(
            """{"state": "done", "heading": "Session done", "summary": "5 puzzles, 3 solved.",
                "logged": "'Drill and puzzles' is ticked off on Today.", "more_label": "5 more"}"""
        )
        assertEquals("done", done.state)
        assertEquals("5 more", done.moreLabel)
        val session = parseDone("""{"heading": "Session done", "summary": "5 puzzles, 3 solved.", "logged": "x"}""")
        assertEquals("5 puzzles, 3 solved.", session.summary)
        assertEquals("x", session.logged)
    }

    @Test
    fun endgameButtonsAndTopics() {
        val play = parseEndgame(
            """{"top": "K+R vs K · This session: 1 of 2 solved", "state": "player", "board": null,
                "prompt": "You play White: mate the lone king.", "lesson": [], "setup": "",
                "feedback": [["good", "Still winning"], ["", ": mate in 11."]],
                "buttons": {"takeback": true, "takeback_primary": false, "playon": false, "hint": true,
                            "giveup": true, "again": "", "next": false}}"""
        )
        assertTrue(play.buttons.takeback)
        assertTrue(play.buttons.hint)
        assertFalse(play.buttons.playon)
        assertEquals("", play.buttons.again)
        assertEquals(Pair("good", "Still winning"), play.feedback[0])

        val menu = parseEndgamesMenu(
            """{"topics": [{"id": "kq", "name": "K+Q vs K", "line": "mastered", "mastered": true, "selected": false},
                           {"id": "kr", "name": "K+R vs K", "line": "1 of 3", "mastered": false, "selected": true,
                            "intro": "Mate with king and rook.",
                            "method": [[["b", "Cut"], ["", " the king off."]]], "show_method": false}],
                "session_line": "This session: 0 of 2 solved", "can_done": true}"""
        )
        assertEquals(2, menu.topics.size)
        assertTrue(menu.topics[0].mastered)
        assertTrue(menu.topics[1].selected)
        assertEquals("Mate with king and rook.", menu.topics[1].intro)
        assertEquals(listOf(listOf("b" to "Cut", "" to " the king off.")), menu.topics[1].method)
        assertTrue(menu.topics[0].method.isEmpty())
        assertTrue(menu.canDone)
    }

    @Test
    fun messageAndPgnAndCategories() {
        assertEquals("Logged.", parseMessage("""{"message": "Logged."}"""))
        assertEquals("Something went wrong: x", parseMessage("""{"error": "error", "text": "Something went wrong: x"}"""))
        val pgn = parsePgn("""{"pgn": "1. e4 *", "name": "Drill card"}""")
        assertEquals("1. e4 *", pgn.pgn)
        val categories = parseCategories("""{"categories": ["Hung a piece", "Allowed a tactic"], "current": "Hung a piece"}""")
        assertEquals("Allowed a tactic", categories.categories[1])
        assertEquals("Hung a piece", categories.current)
    }

    @Test
    fun gamesScreenRowsFiltersAndWaitingLine() {
        val list = parseGamesList(
            """{"title": "Games", "filters": [{"id": "all", "label": "All games (5)", "selected": false},
                                              {"id": "count", "label": "Games that count (3)", "selected": true}],
                "query": "", "count_line": "5 games, 3 count for training, 2 don't",
                "waiting_line": "1 game waits for analysis. The phone analyses them while it charges, or your PC does when it's on.",
                "rows": [{"id": 7, "opponent": "mkrause (1790)", "result": "Win", "result_style": "good",
                          "line2": "18 Dec · White · Rapid · Lichess", "line3": "Accuracy 84% · 1 ?? · 2 ?", "dimmed": false},
                         {"id": 8, "opponent": "bob (1500)", "result": "Draw", "result_style": "muted",
                          "line2": "17 Dec · Black · Blitz · PGN", "line3": "Not analysed · set your side", "dimmed": true}],
                "empty": null}"""
        )
        assertNull(list.problem)
        assertEquals(listOf("all", "count"), list.filters.map { it.id })
        assertTrue(list.filters[1].selected)
        assertEquals(2, list.rows.size)
        assertEquals(
            GameRow(7, "mkrause (1790)", "Win", "good", "18 Dec · White · Rapid · Lichess", "Accuracy 84% · 1 ?? · 2 ?", false),
            list.rows[0],
        )
        assertTrue(list.rows[1].dimmed)
        assertNull(list.empty)
    }

    @Test
    fun gamesEmptyStateSyncAndErrors() {
        val list = parseGamesList(
            """{"title": "Games", "filters": [], "query": "", "count_line": "", "waiting_line": "", "rows": [],
                "empty": {"heading": "No games yet", "text": "Sync games asks your backend for your newest games."}}"""
        )
        assertEquals("No games yet", list.empty!!.title)
        assertTrue(list.rows.isEmpty())
        assertEquals(Problem("error", "Something broke."), parseGamesList("""{"error": "error", "text": "Something broke."}""").problem)

        val sync = parseGamesSync("""{"state": "ok", "toast": "Sync done: 2 new games, 5 already here."}""")
        assertEquals("ok", sync.state)
        assertEquals("Sync done: 2 new games, 5 already here.", sync.toast)
        assertEquals("Can't reach your backend. Try again when you're online.",
            parseGamesSync("""{"state": "offline", "toast": "Can't reach your backend. Try again when you're online."}""").toast)
    }

    @Test
    fun gameActionsAndActionResults() {
        val actions = parseGameActions(
            """{"title": "qaplayer vs mkrause", "actions": [{"id": "open", "label": "Open"},
                                                           {"id": "website", "label": "Open on website"}]}""",
            7,
        )
        assertEquals(7, actions.id)
        assertEquals(listOf("open", "website"), actions.actions.map { it.id })
        assertEquals("Open on website", actions.actions[1].label)

        val result = parseGameActionResult("""{"toast": "", "url": "https://lichess.org/abc", "pgn": ""}""")
        assertEquals("https://lichess.org/abc", result.url)
        assertEquals("", result.pgn)
    }

    @Test
    fun notAnalysedGameHasNoGraph() {
        val view = parseGameView(
            """{"id": 7, "title": "qaplayer vs mkrause", "header": "qaplayer (1700) vs mkrause (1790) · 0-1",
                "sub": "18 Dec · Rapid · Sicilian · not analysed yet", "analysed": false,
                "board": {"svg": "<svg/>", "fen": "8/8/8/8/8/8/8/8 w - - 0 1", "flip": false, "legal": [], "promotion": "queen"},
                "label": "Start position", "ply": 0, "last_ply": 62, "graph": null,
                "detail": [["", "This game isn't analysed yet. "], ["b", "Analyse now"]],
                "moves": [{"no": 1, "white": {"ply": 1, "san": "e4", "mark": "", "style": ""}, "black": null}],
                "mistakes": [], "mistakes_empty": "Analyse the game to see your mistakes.", "notes": "",
                "notes_hint": "Write down what you thought.", "hide_engine": false, "hidden_text": "",
                "menu": [{"id": "share", "label": "Share PGN…"}, {"id": "flip", "label": "Flip board"}],
                "analysing": false}"""
        )
        assertEquals(7, view.id)
        assertFalse(view.analysed)
        assertNull(view.graph)
        assertTrue(view.board != null)
        assertEquals("Start position", view.label)
        assertNull(view.moves[0].black)
        assertEquals("e4", view.moves[0].white!!.san)
        assertEquals("Analyse the game to see your mistakes.", view.mistakesEmpty)
        assertEquals(listOf("share", "flip"), view.menu.map { it.id })
        assertEquals(Pair("b", "Analyse now"), view.detail[1])
        assertNull(view.problem)
    }

    @Test
    fun analysedGameHasGraphMarksAndMistakes() {
        val view = parseGameView(
            """{"id": 7, "title": "qaplayer vs mkrause", "header": "qaplayer (1700) vs mkrause (1790) · 0-1",
                "sub": "18 Dec · Rapid · Sicilian · accuracy 61%", "analysed": true, "board": null,
                "label": "14...Bxc3", "ply": 27, "last_ply": 62,
                "graph": {"points": [48.5, 51.0, 47.2], "marks": [{"ply": 27, "style": "serious"}, {"ply": 3, "style": "warning"}]},
                "detail": [["serious b", "Serious."]], "moves": [],
                "mistakes": [{"ply": 27, "move": "14...Bxc3", "mark": "?", "style": "serious",
                              "category": "Hung a piece", "better": "Nf3"}],
                "mistakes_empty": "", "notes": "Thought it was safe.", "notes_hint": "Write down.",
                "hide_engine": false, "hidden_text": "", "menu": [], "analysing": false}"""
        )
        assertTrue(view.analysed)
        val graph = view.graph!!
        assertEquals(3, graph.points.size)
        assertEquals(51.0, graph.points[1].toDouble(), 0.001)
        assertEquals(GraphMark(27, "serious"), graph.marks[0])
        assertEquals(GameMistake(27, "14...Bxc3", "?", "serious", "Hung a piece", "Nf3"), view.mistakes[0])
        assertEquals("Thought it was safe.", view.notes)
        assertTrue(view.menu.isEmpty())
    }

    @Test
    fun gameCategoriesAndNotesSaved() {
        val categories = parseGameCategories(
            """{"title": "Category (change it if wrong)",
                "options": [{"id": "hung", "label": "Hung a piece", "selected": true},
                            {"id": "tactic", "label": "Allowed a tactic", "selected": false}]}"""
        )
        assertEquals("Category (change it if wrong)", categories.title)
        assertEquals(CategoryOption("hung", "Hung a piece", true), categories.options[0])
        assertEquals("Allowed a tactic", categories.options[1].label)
        assertEquals("Saved", parseSaved("""{"saved": "Saved"}"""))
    }

    @Test
    fun planWithFocusDaysAndTicks() {
        val plan = parsePlan(
            """{"title": "Plan", "sub": "Your week · 300 min",
                "focus": {"title": "Forks", "text": "Look for the knight check.",
                          "action": {"kind": "drill", "label": "Practise · 3 cards", "arg": "Forks"}},
                "days": [{"name": "Monday", "date": "2026-12-21", "today": false, "minutes_text": "60 min",
                          "tasks": [{"id": 1, "title": "Forks", "line2": "Tactics · Look for checks",
                                     "minutes_text": "20 min", "tickable": true, "done": true}]},
                         {"name": "Tuesday", "date": "2026-12-22", "today": true, "minutes_text": "Rest day", "tasks": []}],
                "footer": "Change your week on your PC: Plan › Week.", "toast": "Ticked off: Forks"}"""
        )
        assertNull(plan.problem)
        val action = plan.focus!!.action!!
        assertEquals("drill", action.kind)
        assertEquals("Practise · 3 cards", action.label)
        assertEquals(2, plan.days.size)
        assertTrue(plan.days[1].today)
        assertEquals("Rest day", plan.days[1].minutesText)
        assertEquals(PlanTaskRow(1, "Forks", "Tactics · Look for checks", "20 min", true, true), plan.days[0].tasks[0])
        assertEquals("Ticked off: Forks", plan.toast)
    }

    @Test
    fun analysisSettingsAndRunAnswers() {
        val settings = parseAnalysisSettings(
            """{"enabled": true, "title": "Analyse games while charging",
                "help": "Only games no device has analysed yet. Your PC analyses them too when it's on.",
                "status": "Last: analysed 2 games at 03:14"}"""
        )
        assertTrue(settings.enabled)
        assertEquals("Analyse games while charging", settings.title)
        assertEquals("Last: analysed 2 games at 03:14", settings.status)

        val run = parseAnalysisRun("""{"analysed": 2, "skipped": 1, "cards": 5, "status": "Last: analysed 2 games at 03:14"}""")
        assertEquals(2, run.analysed)
        assertEquals(1, run.skipped)
        assertEquals(5, run.cards)
    }

    @Test
    fun roundReportsNewGames() {
        assertEquals(3, parseRound("""{"state": "ok", "message": "", "new_games": 3}""").newGames)
        assertEquals(0, parseRound("""{"state": "ok", "message": ""}""").newGames)
    }

    @Test
    fun booksScreenWithRedoAndBooks() {
        val books = parseBooks(
            """{"title": "Books", "scan": "Scan a page", "empty": null,
                "redo": {"title": "2 exercises to redo", "text": "The ones you missed, due today", "button": "Redo"},
                "books": [{"uid": "b1", "name": "Chess Puzzles", "line1": "14 pages",
                           "line2": "12 exercises · 10 solved · 2 to redo"}]}"""
        )
        assertNull(books.problem)
        assertNull(books.empty)
        assertEquals("Redo", books.redo!!.button)
        assertEquals(BookRow("b1", "Chess Puzzles", "14 pages", "12 exercises · 10 solved · 2 to redo"), books.books[0])

        val empty = parseBooks(
            """{"title": "Books", "scan": "Scan a page",
                "empty": {"title": "No books yet", "text": "Photograph a page of any book with diagrams.", "button": "Scan a page"},
                "redo": null, "books": []}"""
        )
        assertEquals("Scan a page", empty.empty!!.button)
        assertNull(empty.redo)
        assertTrue(empty.books.isEmpty())
    }

    @Test
    fun openBookGivesPagesMenuAndDeleteWords() {
        val book = parseBook(
            """{"uid": "b1", "name": "Chess Puzzles",
                "pages": [{"uid": "p14", "title": "Page 14", "line": "12 exercises · 10 solved · 2 to redo"}],
                "menu": [{"id": "rename", "label": "Rename book"}, {"id": "delete", "label": "Delete book"}],
                "delete": {"title": "Delete Chess Puzzles?", "text": "Its pages and exercises are deleted on all your devices.",
                           "confirm": "Delete", "cancel": "Keep it"}}"""
        )
        assertEquals("p14", book.pages[0].uid)
        assertEquals(listOf("rename", "delete"), book.menu.map { it.id })
        assertEquals("Keep it", book.delete!!.cancel)
        assertNull(parseBook("""{"error": "error", "text": "Gone."}""").pages.firstOrNull())
    }

    @Test
    fun readPageWithDiagramsAndForm() {
        val scan = parseScanView(
            """{"state": "read", "title": "3 diagrams found", "text": "2 read. 1 to check: 7.",
                "diagrams": [{"n": 1, "board": {"svg": "<svg/>", "fen": "8/8/8/8/8/8/8/8 w - - 0 1", "flip": false, "legal": [], "promotion": "queen"},
                              "status": "read", "turn": "white"},
                             {"n": 2, "board": null, "status": "check", "turn": "black"}],
                "turn_line": "White on 1, Black on 1", "books": [{"uid": "b1", "name": "Chess Puzzles"}], "book_uid": "b1",
                "new_book": "", "page": 14, "task": "find",
                "tasks": [{"id": "find", "title": "Find the move", "text": "We check your answer with Stockfish."}],
                "task_text": "", "error": null, "primary": {"id": "check", "label": "Check 1 diagram"},
                "retake": "Retake", "problem": ""}"""
        )
        assertNull(scan.failure)
        assertEquals("read", scan.diagrams[0].status)
        assertEquals("<svg/>", scan.diagrams[0].board!!.svg)
        assertNull(scan.diagrams[1].board)
        assertEquals(14, scan.page)
        assertEquals("b1", scan.bookUid)
        assertNull(scan.error)
        assertEquals(Choice("check", "Check 1 diagram"), scan.primary)
        assertEquals("", scan.problem)
    }

    @Test
    fun blurryAndNoDiagramErrorsHaveButtons() {
        val blurry = parseScanView(
            """{"state": "blurry", "title": "2 diagrams found, 1 too blurry to read", "text": "", "diagrams": [],
                "error": {"title": "1 diagram found, 1 too blurry to read", "text": "Retake the photo, or check those squares by hand.",
                          "buttons": [{"id": "retake", "label": "Retake"}, {"id": "check", "label": "Check by hand"}]},
                "problem": ""}"""
        )
        assertEquals(Choice("check", "Check by hand"), blurry.error!!.buttons[1])

        val none = parseScanView(
            """{"state": "none", "title": "Scan a page", "diagrams": [],
                "error": {"title": "No diagrams on this photo", "text": "Hold the phone flat over the page.",
                          "buttons": [{"id": "retake", "label": "Retake"}, {"id": "cancel", "label": "Cancel"}]}}"""
        )
        assertTrue(none.diagrams.isEmpty())
        assertEquals("cancel", none.error!!.buttons[1].id)

        assertEquals(Problem("error", "Gone."), parseScanView("""{"error": "error", "text": "Gone."}""").failure)
    }

    @Test
    fun diagramCheckWithPaletteTurnsAndNext() {
        val fix = parseFix(
            """{"n": 7, "title": "Diagram 7 of 12", "sub": "1 square to check",
                "board": {"svg": "<svg/>", "fen": "8/8/8/8/8/8/8/8 w - - 0 1", "flip": false, "legal": [], "promotion": "queen"},
                "square": "e5", "text": "e5: we read a black bishop, 62 % sure.",
                "ask": "Tap the piece that stands there in the book.",
                "pieces": [{"id": "P", "label": "White pawn"}, {"id": ".", "label": "Empty square"}],
                "turn": "white", "turns": [{"id": "white", "label": "White to move"}, {"id": "black", "label": "Black to move"}],
                "problem": null, "leave": "Leave it out", "next": {"id": "diagram", "label": "Next diagram"}}"""
        )
        assertEquals(7, fix.n)
        assertEquals("e5", fix.square)
        assertTrue(fix.board != null)
        assertEquals(Choice(".", "Empty square"), fix.pieces[1])
        assertEquals("black", fix.turns[1].id)
        assertNull(fix.problem)
        assertEquals(Choice("diagram", "Next diagram"), fix.next)

        val impossible = parseFix(
            """{"n": 9, "title": "Diagram 9", "problem": {"title": "Diagram 9 can't be right: White has two kings",
                "text": "Check the marked squares."}, "pieces": [], "turns": [], "next": {"id": "done", "label": "Done"}}"""
        )
        assertEquals("Diagram 9 can't be right: White has two kings", impossible.problem!!.title)
    }

    @Test
    fun savedPageAndReplaceDialog() {
        val exists = parseSave(
            """{"saved": false, "exists": {"title": "Page 14 is already in Chess Puzzles",
                "text": "Scanning it again replaces the positions. Your answers stay.", "replace": "Replace", "cancel": "Cancel"},
                "problem": ""}"""
        )
        assertFalse(exists.saved)
        assertEquals("Replace", exists.exists!!.replace)

        val saved = parseSave(
            """{"saved": true, "exists": null, "title": "Page 14 saved: 12 exercises",
                "text": "The photo is deleted from this phone.", "page_uid": "p14",
                "buttons": [{"id": "solve", "label": "Solve exercise 1"}, {"id": "later", "label": "Later"}], "problem": ""}"""
        )
        assertNull(saved.exists)
        assertEquals("p14", saved.pageUid)
        assertEquals(Choice("later", "Later"), saved.buttons[1])
    }

    @Test
    fun exerciseVerdictLineAndPageDone() {
        val solved = parseExercise(
            """{"title": "Exercise 1 of 12", "sub": "Chess Puzzles · page 14", "board": null,
                "prompt": "White to move.", "hint": "Make your move on the screen. One try.", "answered": true, "kind": "find",
                "result": {"kind": "solved", "title": "Solved", "spans": [["", "Qxf7# is the move."]],
                           "book": "From the book: mate in one", "grade": "Good"},
                "mark": null, "line": {"labels": ["1. Qxf7#"], "pos": 1},
                "buttons": [{"id": "next", "label": "Next exercise"}], "done": null, "page_uid": "p14", "book_uid": "b1"}"""
        )
        assertEquals("solved", solved.result!!.kind)
        assertEquals(listOf("" to "Qxf7# is the move."), solved.result!!.spans)
        assertEquals(listOf("" to "Good"), solved.result!!.grade)
        assertEquals(1, solved.line!!.pos)
        assertEquals(Choice("next", "Next exercise"), solved.buttons[0])
        assertNull(solved.done)

        val mark = parseExercise(
            """{"title": "Exercise 4: check the answer booklet", "kind": "other", "answered": false,
                "mark": {"title": "Exercise 4: check the answer booklet", "task": "From the book: Mate in one",
                         "text": "Wrong ones stay on the page, to redo.", "right": "Right", "wrong": "Wrong"},
                "buttons": [{"id": "show", "label": "Show the answer"}]}"""
        )
        assertEquals("Right", mark.mark!!.right)
        assertEquals("other", mark.kind)

        val done = parseExercise(
            """{"title": "Position 12 of 12", "answered": true, "kind": "positions", "buttons": [],
                "done": {"title": "Page 14 done: 10 of 12 solved", "text": "The 2 you missed come back in your drill.",
                         "next_page": 15, "buttons": [{"id": "scan", "label": "Scan page 15"}, {"id": "books", "label": "Back to Books"}]},
                "page_uid": "p14", "book_uid": "b1"}"""
        )
        assertEquals(15, done.done!!.nextPage)
        assertEquals(Choice("scan", "Scan page 15"), done.done!!.buttons[0])

        val lastPage = parseExercise(
            """{"title": "Done", "done": {"title": "Page 14 done", "text": "", "next_page": null,
                "buttons": [{"id": "books", "label": "Back to Books"}]}}"""
        )
        assertNull(lastPage.done!!.nextPage)

        val illegal = parseExercise(
            """{"title": "Exercise 1 of 2", "board": {"svg": "<svg/>", "fen": "8/8/8/8/8/8/8/8 w - - 0 1", "flip": false,
                "legal": [], "promotion": "queen"}, "error": "That move isn't legal here."}"""
        )
        assertEquals("Exercise 1 of 2", illegal.title)
        assertEquals("That move isn't legal here.", illegal.failure!!.text)

        val failed = parseExercise("""{"error": "error", "text": "Something went wrong: no page."}""")
        assertEquals("", failed.title)
        assertEquals("Something went wrong: no page.", failed.failure!!.text)
    }

    @Test
    fun planShowsBooksLine() {
        val plan = parsePlan(
            """{"title": "Plan", "sub": "", "focus": null, "days": [], "footer": "", "toast": "",
                "books_line": "Next in your books: Chess Puzzles, page 15."}"""
        )
        assertEquals("Next in your books: Chess Puzzles, page 15.", plan.booksLine)
        assertEquals("", parsePlan("""{"title": "Plan", "days": []}""").booksLine)
    }

    @Test
    fun eboardSessionAndFeedAnswers() {
        val session = parseEboardSession(
            """{"service": "6e400001-b5a3-f393-e0a9-e50e24dcca9e", "rx": "6e400002-b5a3-f393-e0a9-e50e24dcca9e",
                "tx": "6e400003-b5a3-f393-e0a9-e50e24dcca9e", "cccd": "00002902-0000-1000-8000-00805f9b34fb",
                "key": "0a01", "after_key_ms": 300, "start": ["0b00", "0c00", "0d00"], "dump": "4200",
                "dump_tries": 5, "dump_every_ms": 1500, "battery": "4c00", "battery_every_s": 120,
                "leds_off": "0e00", "settle_ms": 250}"""
        )
        assertEquals("0a01", session.key)
        assertEquals(300L, session.afterKeyMs)
        assertEquals(listOf("0b00", "0c00", "0d00"), session.start)
        assertEquals(5, session.dumpTries)
        assertEquals(120L, session.batteryEveryS)
        assertEquals(250L, session.settleMs)

        val feed = parseEboardFeed("""{"dumped": false, "settle": true, "leds": "", "status": "move seen"}""")
        assertFalse(feed.dumped)
        assertTrue(feed.settle)
        assertEquals("", feed.leds)
        assertEquals("move seen", feed.status)
    }

    @Test
    fun eboardStatusSettingsAndDetect() {
        val status = parseEboardStatus("""{"line": "Pegasus: your move · battery 80%", "connected": true, "known": true}""")
        assertEquals("Pegasus: your move · battery 80%", status.line)
        assertTrue(status.connected && status.known)

        val settings = parseEboardSettings(
            """{"title": "Electronic board", "description": "Play puzzles on a Pegasus.",
                "status": "Not connected. Last board: Pegasus", "connected": false, "known": true, "address": "AA:BB",
                "buttons": [{"id": "connect", "label": "Connect board"}, {"id": "forget", "label": "Forget this board"}],
                "reconnect_line": ""}"""
        )
        assertEquals(listOf("connect", "forget"), settings.buttons.map { it.id })
        assertEquals("Connect board", settings.buttons[0].label)
        assertEquals("AA:BB", settings.address)
        assertFalse(settings.connected)

        val detect = parseEboardDetect("""{"move": "e2e4", "leds": "0f01", "status": "your move"}""")
        assertEquals("e2e4", detect.move)
        assertEquals("0f01", detect.leds)
    }

    @Test
    fun lichessPollWithErrorAndDone() {
        val poll = parseLichessPoll(
            """{"title": "Lichess", "text": "Not connected.", "connected": false, "can_play": false, "waiting": false,
                "buttons": [{"id": "connect", "label": "Connect Lichess"}], "done": true,
                "error": "You didn't allow the connection on Lichess."}"""
        )
        assertTrue(poll.done)
        assertEquals("You didn't allow the connection on Lichess.", poll.error)
        assertEquals(listOf("connect"), poll.settings.buttons.map { it.id })
        assertFalse(poll.settings.waiting)
    }

    @Test
    fun playSetupAndPlayingView() {
        val setup = parsePlaySetup(
            """{"signed_in": true, "can_play": true, "need": null,
                "resume": {"text": "A game against mkrause is still going on (White, 3 min).", "button": "Continue it"},
                "title": "Play on Lichess", "text": "Real games on Lichess, here in the app.",
                "opponents": [{"id": "seek", "label": "Someone on Lichess"}, {"id": "ai", "label": "Lichess computer"}],
                "clocks": ["10+5", "15+10", "30+0"], "default_clock": "15+10",
                "colours": [{"id": "random", "label": "Random"}, {"id": "white", "label": "White"}],
                "buttons": {"seek": "Find an opponent", "friend": "Send the challenge", "ai": "Start the game"},
                "chesscom": {"title": "Play on Chess.com", "text": "Hands the Pegasus to the Chess.com app.",
                             "button": "Play on Chess.com"}}"""
        )
        assertNull(setup.need)
        assertEquals("Continue it", setup.resume!!.button)
        assertEquals(listOf("seek", "ai"), setup.opponents.map { it.id })
        assertEquals("15+10", setup.defaultClock)
        assertEquals("Start the game", setup.buttons.ai)

        val view = parsePlayView(
            """{"state": "playing", "waiting_text": "", "board": null,
                "me": {"name": "qaplayer", "clock": "0:45", "low": true},
                "opp": {"name": "mkrause", "clock": "12:40", "low": false},
                "status": [["b", "Your move."]], "offer": null,
                "buttons": [{"id": "draw", "label": "Offer draw", "enabled": true},
                            {"id": "resign", "label": "Resign", "enabled": true}],
                "over": null, "notification": {"title": "Lichess game against mkrause", "text": "Your move · 0:45"},
                "url": "https://lichess.org/abc"}"""
        )
        assertEquals("playing", view.state)
        assertTrue(view.me!!.low)
        assertFalse(view.opp!!.low)
        assertEquals(Pair("b", "Your move."), view.status[0])
        assertEquals(listOf("draw", "resign"), view.buttons.map { it.id })
        assertNull(view.over)
        assertEquals("Your move · 0:45", view.notification!!.text)
        assertNull(view.error)
    }

    @Test
    fun playOverKeepsGameIdOrNull() {
        val over = parsePlayView(
            """{"state": "over", "waiting_text": "", "board": null, "me": null, "opp": null, "status": [],
                "offer": null, "buttons": [], "over": {"result": "1-0", "text": "You won by checkmate.", "game_id": 42},
                "notification": null, "url": ""}"""
        )
        assertEquals(42, over.over!!.gameId)
        val noGame = parsePlayView("""{"state": "over", "over": {"result": "", "text": "Aborted.", "game_id": null}}""")
        assertNull(noGame.over!!.gameId)
        assertNull(noGame.notification)
    }

    @Test
    fun playErrorAnswerGivesErrorText() {
        val view = parsePlayView("""{"error": "not_signed_in", "text": "Connect Lichess first."}""")
        assertEquals("Connect Lichess first.", view.error)
        assertEquals("", view.state)
    }

    @Test
    fun setupViewWithStepsCurrentAndWrongSquare() {
        val setup = parseSetup(
            """{"title": "Set up exercise 1", "sub": "Chess Puzzles · page 14",
                "steps": [{"text": "Board cleared", "done": true, "current": false},
                          {"text": "Kings e1, e8", "done": false, "current": true}],
                "current": {"title": "Kings on e1 and e8", "text": "Step 2 of 4. Put them on the lit squares; the next step starts by itself."},
                "wrong": {"title": "Something stands on e4, which stays empty", "text": "Take it off; e4 is lit. The setup goes on by itself."},
                "note": "The Pegasus feels where pieces stand, not which ones.",
                "buttons": [{"id": "all", "label": "Light all squares"}, {"id": "screen", "label": "Solve on screen"}],
                "done": null, "leds": "0b0c", "no_board": null}"""
        )
        assertNull(setup.problem)
        assertEquals(listOf(true, false), setup.steps.map { it.done })
        assertTrue(setup.steps[1].current)
        assertEquals("Kings on e1 and e8", setup.current!!.title)
        assertEquals("Something stands on e4, which stays empty", setup.wrong!!.title)
        assertEquals(Choice("screen", "Solve on screen"), setup.buttons[1])
        assertNull(setup.done)
        assertNull(setup.noBoard)
        assertEquals("0b0c", setup.leds)
    }

    @Test
    fun setupNoBoardAndFailedCall() {
        val noBoard = parseSetup(
            """{"title": "Set up exercise 1", "steps": [], "no_board": {"title": "The Pegasus isn't connected",
                "text": "Turn it on, or set the position up by hand from the screen.",
                "buttons": [{"id": "connect", "label": "Connect"}, {"id": "screen", "label": "Set up by hand"}]}}"""
        )
        assertEquals("Set up by hand", noBoard.noBoard!!.buttons[1].label)
        assertNull(noBoard.problem)

        val failed = parseSetup("""{"error": "error", "text": "Something went wrong: no exercise."}""")
        assertEquals(Problem("error", "Something went wrong: no exercise."), failed.problem)
        assertTrue(failed.steps.isEmpty())
    }

    @Test
    fun recordStartAndRecordingViews() {
        val start = parseRecordStart(
            """{"title": "Record a game", "sides": [{"id": "white", "label": "White"}, {"id": "black", "label": "Black"}],
                "side": "white", "opponent": "", "waiting": "Set up the start position on the board.",
                "start": {"label": "Waiting for the start position…", "enabled": false}, "leds": "0d02", "no_board": null}"""
        )
        assertEquals(Choice("black", "Black"), start.sides[1])
        assertFalse(start.start.enabled)
        assertEquals("0d02", start.leds)
        assertNull(start.noBoard)

        val view = parseRecord(
            """{"board": {"svg": "<svg/>", "fen": "8/8/8/8/8/8/8/8 w - - 0 1", "flip": false, "legal": ["e2e4"], "promotion": "queen"},
                "moves": ["1. e4", "e5"], "status": "White to move.",
                "buttons": [{"id": "takeback", "label": "Take back", "enabled": true}, {"id": "end", "label": "End the game", "enabled": true}],
                "leds": ""}"""
        )
        assertEquals(listOf("1. e4", "e5"), view.moves)
        assertEquals("takeback", view.buttons[0].id)
        assertEquals(listOf("e2e4"), view.board!!.legal)
        assertNull(view.problem)
    }

    @Test
    fun recordEndChoicesAndSavedCard() {
        val end = parseRecordEnd(
            """{"title": "How did it end?", "results": [{"id": "1-0", "label": "1-0"}, {"id": "1/2-1/2", "label": "½-½"},
                {"id": "0-1", "label": "0-1"}, {"id": "*", "label": "Unfinished"}], "save": "Save the game", "keep": "Keep recording"}"""
        )
        assertEquals("*", end.results[3].id)
        assertEquals("Keep recording", end.keep)

        val saved = parseRecordSaved(
            """{"title": "Saved: you – opponent, 1-0", "text": "It's in the Games tab now and gets analysed there.",
                "game_id": 42, "buttons": [{"id": "open", "label": "Open the game"}, {"id": "train", "label": "Back to Train"}]}"""
        )
        assertEquals(42, saved.gameId)
        assertEquals("train", saved.buttons[1].id)

        val failed = parseRecordSaved("""{"error": "error", "text": "Gone."}""")
        assertNull(failed.gameId)
        assertEquals(Problem("error", "Gone."), failed.problem)
    }

    @Test
    fun gameWithItsGoodTab() {
        val view = parseGameView(
            """{"id": 27, "sub": "4 good moves, 7 blunders", "sub_good": "4 good moves", "label": "13...Nxg4!",
                "label_style": "good", "ply": 25, "shown": 26, "tab": "good",
                "tabs": [{"id": "moves", "label": "Moves"}, {"id": "good", "label": "Good (4)"}],
                "good": [{"ply": 26, "move": "13...Nxg4!", "line": "Wins a bishop after 13.Bg4", "kind": "Caught a slip"}],
                "good_empty": "", "facts_title": "THE WHOLE GAME",
                "facts": [{"title": "Clean stretch", "line": "Moves 1–7 without a mistake"}]}"""
        )
        assertEquals("good", view.tab)
        assertEquals(GameTab("good", "Good (4)"), view.tabs[1])
        assertEquals(GoodMove(26, "13...Nxg4!", "Wins a bishop after 13.Bg4", "Caught a slip"), view.good.single())
        assertEquals(GameFact("Clean stretch", "Moves 1–7 without a mistake"), view.facts.single())
        assertEquals("4 good moves", view.subGood)
        assertEquals("good", view.labelStyle)
        assertEquals(26, view.shown)
    }

    @Test
    fun praiseOnTodayInAListAndAfterASession() {
        val today = parseToday(
            """{"best_move": {"title": "Your best move this week", "text": "13...Nxg4 against mkrause wins a bishop",
                "line": "17 Dec", "game_id": 27, "at": 25}}"""
        )
        assertEquals(BestMove("Your best move this week", "13...Nxg4 against mkrause wins a bishop", "17 Dec", 27, 25), today.bestMove)
        assertNull(parseToday("""{"best_move": null}""").bestMove)
        val list = parseGamesList("""{"rows": [{"id": 27, "good": "13...Nxg4 wins a bishop"}]}""")
        assertEquals("13...Nxg4 wins a bishop", list.rows.single().good)

        val left = parseDrillLeave("""{"message": "Logged.", "praise": {"title": "1 of", "text": "8...Be6"}, "none_solved": ""}""")
        assertEquals(SessionDone("", "", "Logged.", Praise("1 of", "8...Be6"), ""), left)
        val none = parsePuzzle("""{"state": "done", "praise": null, "none_solved": "None solved this time."}""")
        assertNull(none.praise)
        assertEquals("None solved this time.", none.noneSolved)
    }

    @Test
    fun progressWithBetterAndBestMoves() {
        val progress = parseProgress(
            """{"better": {"title": "Getting better", "text": "Your last 10", "good": true,
                           "rows": [{"title": "Hung a piece", "text": "4 times, down from 9"}]},
                "best": {"title": "Your best moves", "text": "Tap one", "rows": [
                    {"move": "13...Nxg4!", "line": "17 Dec · mkrause · wins a bishop", "game_id": 27, "ply": 25}]}}"""
        )
        assertEquals(BetterCard("Getting better", "Your last 10", true, listOf(Praise("Hung a piece", "4 times, down from 9"))), progress.better)
        assertEquals(BestRow("13...Nxg4!", "17 Dec · mkrause · wins a bishop", 27, 25), progress.best?.rows?.single())
    }

    @Test
    fun progressWithTilesChartsAndRecentMistakes() {
        val progress = parseProgress(
            """{"title": "Progress", "scope": {"head": "All 20 games count.", "rest": "", "change": "Change on your PC: Plan › Games that count."},
                "tcs": [{"id": "all", "label": "All types"}, {"id": "rapid", "label": "Rapid"}], "tc": "rapid",
                "ranges": [{"id": 20, "label": "Last 20 games"}, {"id": 0, "label": "All games"}], "last": 20,
                "empty": null, "coach": {"title": "Coach's review", "headline": "Stop hanging pieces", "date": "21 Dec", "button": "Read it"},
                "tiles": [{"title": "Accuracy", "value": "81%", "sub": "▲ 1.2 vs previous 20", "good": true},
                          {"title": "Blunders per game", "value": "–", "sub": "", "good": null}],
                "rating": {"title": "Rating over time", "text": "t", "series": [{"name": "Rapid", "color": "#338ced",
                    "points": [[0.0, 1500, "2026-12-01"], [4.5, 1520, "2026-12-05"]]}]},
                "errors": {"title": "Errors per game", "text": "t", "series": []},
                "accuracy": {"title": "Accuracy", "text": "t", "series": []},
                "bars": [{"id": "cats", "title": "Your mistake types", "text": "t", "empty": "",
                          "rows": [{"label": "Hung a piece", "value": 3.0, "text": "3 of 9 errors (33%)"}]}],
                "openings": {"title": "Openings", "text": "t", "rows": [{"title": "Sicilian", "line": "White · 4 games"}]},
                "recent": {"title": "Recent mistakes and blunders", "text": "t", "rows": [
                    {"title": "21 Dec · Alex", "line": "3.Nf3  Hung a piece · better was Nc3", "game_id": 42, "ply": 4,
                     "color": "#dc3c3d"}]}}"""
        )
        assertNull(progress.problem)
        assertEquals(Choice("rapid", "Rapid"), progress.tcs[1])
        assertEquals("rapid", progress.tc)
        assertEquals(RangeChoice(0, "All games"), progress.ranges[1])
        assertNull(progress.empty)
        assertEquals("Read it", progress.coach?.button)
        assertEquals(ProgressTile("Accuracy", "81%", "▲ 1.2 vs previous 20", true), progress.tiles[0])
        assertNull(progress.tiles[1].good)
        val line = progress.rating?.series?.single()
        assertEquals("#338ced", line?.color)
        assertEquals(ChartPoint(4.5, 1520.0, "2026-12-05"), line?.points?.get(1))
        assertTrue(progress.errors?.series?.isEmpty() == true)
        assertEquals(BarRow("Hung a piece", 3.0, "3 of 9 errors (33%)"), progress.bars[0].rows[0])
        assertEquals("Sicilian", progress.openings?.rows?.get(0)?.title)
        val mistake = progress.recent?.rows?.get(0)
        assertEquals(42, mistake?.gameId)
        assertEquals(4, mistake?.ply)
    }

    @Test
    fun progressWithoutReviewAndAnEmptyState() {
        val progress = parseProgress(
            """{"title": "Progress", "scope": {"head": "", "rest": "", "change": ""}, "tcs": [], "tc": "all",
                "ranges": [], "last": 20, "empty": {"title": "No analysed games yet", "text": "Progress fills in."},
                "coach": {"title": "No review yet", "text": "Your PC's coach writes one."}, "tiles": [],
                "rating": {"title": "Rating over time", "text": "t", "series": []}, "bars": [], "openings": {"title": "Openings", "text": "t", "rows": []},
                "recent": {"title": "Recent", "text": "t", "rows": []}}"""
        )
        assertEquals("No analysed games yet", progress.empty?.title)
        assertEquals("", progress.coach?.button)
        assertEquals("", progress.coach?.headline)
        assertTrue(progress.recent?.rows?.isEmpty() == true)
    }

    @Test
    fun coachReviewWithSpansChangesAndOlder() {
        val review = parseCoachReview(
            """{"title": "Coach's review", "date": "21 Dec", "headline": "Calm down in the middlegame",
                "assessment": [[["", "You **drop** pieces"], ["b", " when ahead."]], [["", "Second paragraph."]]],
                "weaknesses": [{"n": 1, "title": "Hanging pieces", "evidence": "3 times", "fix": "Check each move"}],
                "week": {"title": "THIS WEEK", "focus": "Look for loose pieces", "theme": "Puzzle theme: fork"},
                "changes": {"title": "SUGGESTED PLAN CHANGES", "rows": [{"summary": "Add a fork drill", "reason": "Often missed",
                    "detail": "Five a day", "state": "Apply it on your PC"}]},
                "phase": {"title": "TRAINING PHASE", "text": "Stay in Phase 2: Tactics. Keep going."},
                "resources": null, "older": [{"uid": "abc", "date": "14 Dec", "headline": "Earlier"}]}"""
        )
        assertNull(review.problem)
        assertEquals(2, review.assessment.size)
        assertEquals(listOf("" to "You **drop** pieces", "b" to " when ahead."), review.assessment[0])
        assertEquals(Weakness(1, "Hanging pieces", "3 times", "Check each move"), review.weaknesses[0])
        assertEquals("Puzzle theme: fork", review.week?.theme)
        assertEquals("Apply it on your PC", review.changes?.rows?.get(0)?.state)
        assertNull(review.resources)
        assertEquals(OlderReview("abc", "14 Dec", "Earlier"), review.older[0])
    }

    @Test
    fun coachReviewErrorAndWidget() {
        val none = parseCoachReview("""{"error": "none", "text": "There's no coach review yet."}""")
        assertEquals(Problem("none", "There's no coach review yet."), none.problem)
        assertTrue(none.assessment.isEmpty())

        val widget = parseWidget("""{"title": "Blunderprint", "cards": "6 cards due", "tasks": "1 of 3 tasks done today"}""")
        assertNull(widget.problem)
        assertEquals("1 of 3 tasks done today", widget.tasks)

        val failed = parseWidget("""{"error": "error", "text": "Gone."}""")
        assertEquals(Problem("error", "Gone."), failed.problem)
        assertEquals("", failed.cards)
    }

    @Test
    fun ownExercise() {
        val view = parseOwn(
            """{"title": "What's hanging?", "back": "Back", "top": "1 of 2 right", "heading": "Right", "tap": true,
                "text": [["good b", "All 2 found"], ["", " in 9 s."]],
                "board": {"svg": "<svg/>", "fen": "8/8/8/8/8/8/8/8 w - - 0 1", "flip": false, "legal": [], "promotion": "ask"},
                "nav": {"label": "1.e4", "back": true, "forward": false},
                "rows": [{"key": "", "title": "Your rook on h1", "line": "undefended", "style": "good"}],
                "buttons": [{"id": "next", "label": "Next position", "primary": true, "enabled": true}],
                "then": "continue", "delay_ms": 300, "message": ""}"""
        )
        assertEquals("Right", view.heading)
        assertEquals(true, view.tap)
        assertEquals(false, view.follow)
        assertEquals(OwnNav("1.e4", back = true, forward = false), view.nav)
        assertEquals(OwnRow("", "Your rook on h1", "undefended", "good"), view.rows.single())
        assertEquals(OwnButton("next", "Next position", primary = true, enabled = true), view.buttons.single())
        assertEquals(300L, view.delayMs)
        assertEquals(true, view.thenContinue)
        assertNull(view.problem)

        val closed = parseOwn("""{"closed": true, "message": "1 min logged", "game": {"id": 27, "ply": 25}}""")
        assertEquals(true, closed.closed)
        assertEquals(OwnGame(27, 25), closed.game)
        assertNull(parseOwn("""{"closed": true, "message": "", "game": null}""").game)
        assertEquals("Gone.", parseOwn("""{"error": "error", "text": "Gone."}""").problem)
        val menu = parseTrainMenu("""{"own": [{"kind": "spot", "title": "Where did it go wrong?", "line": "0 of 9"}]}""")
        assertEquals(OwnPlace("spot", "Where did it go wrong?", "0 of 9"), menu.own.single())
    }

    @Test
    fun milestonesAndSwings() {
        val plan = parsePlan(
            """{"milestones": {"title": "Milestones", "text": "1 of 2 done", "rows": [
                {"id": 11, "title": "30 slow games", "line": "9 of 30 analysed", "done": false, "tickable": false, "share": 0.3},
                {"id": 7, "title": "Read a book", "line": "Done 14 Dec", "done": true, "tickable": true, "share": null}]}}"""
        )
        assertEquals(Milestone(11, "30 slow games", "9 of 30 analysed", done = false, tickable = false, share = 0.3), plan.milestones?.rows?.first())
        assertNull(plan.milestones?.rows?.last()?.share)
        assertNull(parsePlan("{}").milestones)

        val swings = parseProgress(
            """{"swings": {"title": "Winning and lost positions", "text": "+3", "button": "Play it out · 1 position", "groups": [
                {"line": "You won 2 of the 5 games", "good": false, "label": "Wins that got away", "rows": [
                    {"title": "17 Dec", "line": "At best +9.8", "good": false, "game_id": 27, "ply": 59}]}]}}"""
        ).swings
        assertEquals("Play it out · 1 position", swings?.button)
        assertEquals(SwingRow("17 Dec", "At best +9.8", false, 27, 59), swings?.groups?.single()?.rows?.single())
        assertNull(parseProgress("""{"swings": null}""").swings)
    }
}
