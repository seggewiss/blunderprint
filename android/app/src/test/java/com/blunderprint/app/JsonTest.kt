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
            """{"date": "2026-12-21", "due_line": "2 due", "minutes_line": "20 min", "games_line": "1 game",
                "tasks": [{"id": 1, "title": "Forks", "minutes": 10, "done": false},
                          {"id": 2, "title": "Pins", "minutes": 10, "done": true}],
                "rest_day": "", "week_line": "40 of 120 min", "week_minutes": 40, "week_goal": 120,
                "focus_title": "Forks", "focus_text": "Look for the knight check."}"""
        )
        assertNull(today.problem)
        assertEquals("2026-12-21", today.date)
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
}
