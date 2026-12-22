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
}
