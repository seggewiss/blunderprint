package com.blunderprint.app.flow

import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.blunderprint.app.Core
import com.blunderprint.app.GameActions
import com.blunderprint.app.GameCategories
import com.blunderprint.app.GameView
import com.blunderprint.app.GamesList
import com.blunderprint.app.ui.GameScreen
import com.blunderprint.app.ui.GamesScreen
import com.blunderprint.app.ui.openWebsite
import com.blunderprint.app.ui.sharePgn

/** The Games list, which keeps its filter, search and scroll when a game is opened and left again, and an open game. */
class GamesFlow(private val app: AppFlow) {
    var list by mutableStateOf<GamesList?>(null)
    var show by mutableStateOf("count")  // the filter's id
    var query by mutableStateOf("")
    val scroll = LazyListState()
    var syncing by mutableStateOf(false)
    var toast by mutableStateOf<String?>(null)
    var sheet by mutableStateOf<GameActions?>(null)  // the actions sheet of a long-pressed game

    var game by mutableStateOf<GameView?>(null)
    var progress by mutableStateOf<String?>(null)  // the analysis's words while it runs
    var error by mutableStateOf<String?>(null)     // why Analyse now failed
    var back by mutableStateOf(Screen.GAMES)       // where Back from the game goes
    var categories by mutableStateOf<GameCategories?>(null)
    var saved by mutableStateOf("")                // the core's "Saved" after a note

    /** Reloads the list with its filter and search. */
    suspend fun reload() {
        list = Core.gamesScreen(show, query)
    }

    /** Sync games: the button says "Syncing…" meanwhile, then the core's toast, and the list is reloaded. */
    suspend fun syncGames() {
        syncing = true
        try {
            toast = Core.gamesSync().toast.takeIf { it.isNotEmpty() }
            reload()
        } finally {
            syncing = false
        }
    }

    /**
     * An action of a game's actions sheet. "open" opens the game; the others show their toast, a website goes to the
     * browser and a PGN to the share sheet. The list is reloaded after it.
     */
    suspend fun act(id: Int, action: String) {
        if (action == "open") {
            open(id)
            return
        }
        val result = Core.gameAction(id, action)
        toast = result.toast.takeIf { it.isNotEmpty() }
        if (result.url.isNotEmpty()) openWebsite(app.activity, result.url)
        if (result.pgn.isNotEmpty()) sharePgn(app.activity, "Blunderprint game", result.pgn)
        reload()
    }

    /**
     * Opens a game on your best move, or your first mistake, or the start; its note and progress start empty. [at] is
     * the move to open on instead (Today's best move, a row of Progress), and [back] where the back arrow goes.
     */
    suspend fun open(id: Int, at: Int = -1, back: Screen = Screen.GAMES) {
        this.back = back
        saved = ""
        progress = null
        error = null
        game = Core.gameOpen(id, at)
        app.screen = Screen.GAME
    }

    fun close() {
        game = null
        categories = null
        app.screen = back
    }

    /**
     * Analyses the open game on the phone now. Its progress words show under the detail until it's done. When the
     * engine fails, its words stay there instead (until the game is opened again).
     */
    suspend fun analyse() {
        progress = "Analysing…"
        error = null
        try {
            val (view, failed) = Core.gameAnalyse { text -> progress = text }
            game = view
            error = failed.ifEmpty { null }
        } finally {
            progress = null
        }
    }

    /** The overflow menu of the open game. */
    suspend fun menu(id: String) {
        val current = game ?: return
        when (id) {
            "share" -> {
                val pgn = Core.gamePgn()
                sharePgn(app.activity, pgn.name, pgn.pgn)
            }
            "website" -> {
                val result = Core.gameAction(current.id, "website")
                if (result.url.isNotEmpty()) openWebsite(app.activity, result.url)
            }
            "analyse" -> analyse()
            "flip" -> game = Core.gameFlip()
            "spot" -> app.own.open("spot", Screen.GAME, current.id)
        }
    }
}

@Composable
fun GamesScreens(app: AppFlow) {
    val games = app.games
    when (app.screen) {
        Screen.GAMES -> GamesScreen(
            list = games.list,
            query = games.query,
            syncing = games.syncing,
            toast = games.toast,
            actions = games.sheet,
            listState = games.scroll,
            onShow = { show ->
                games.show = show
                app.launch { games.reload() }
            },
            onQuery = { text ->
                games.query = text
                app.launch { games.reload() }
            },
            onSync = { app.launch { games.syncGames() } },
            onOpen = { id -> app.launch { games.open(id) } },
            onActions = { id -> app.launch { games.sheet = Core.gameActions(id) } },
            onAction = { action ->
                val sheet = games.sheet
                games.sheet = null
                if (sheet != null) app.launch { games.act(sheet.id, action) }
            },
            onDismissActions = { games.sheet = null },
            onToastShown = { games.toast = null },
            onPlace = { app.open(it) },
        )
        Screen.GAME -> GameScreen(
            view = games.game,
            progress = games.progress,
            error = games.error,
            categories = games.categories,
            saved = games.saved,
            onBack = { app.back() },
            onMenu = { id -> app.launch { games.menu(id) } },
            onStep = { delta -> app.launch { games.game = Core.gameStep(delta) } },
            onGoto = { ply -> app.launch { games.game = Core.gameGoto(ply) } },
            onFocus = { ply -> app.launch { games.game = Core.gameGoto(ply, focus = true) } },
            onAnalyse = { app.launch { games.analyse() } },
            onHideEngine = { on -> app.launch { games.game = Core.gameHideEngine(on) } },
            onOpenCategories = { ply ->
                app.launch {
                    games.categories = null
                    games.categories = Core.gameCategories(ply)
                }
            },
            onCategory = { ply, category ->
                app.launch {
                    games.categories = null
                    games.game = Core.gameSetCategory(ply, category)
                }
            },
            onNotes = { text -> app.launch { games.saved = Core.gameNotes(text) } },
            backLabel = when (games.back) {
                Screen.PROGRESS -> "Back to Progress"
                Screen.TODAY -> "Back to Today"
                Screen.TRAIN -> "Back to Train"
                else -> "Back to Games"
            },
        )
        else -> Unit
    }
}
