// The Pegasus, the Lichess sign-in, Play and recording a game (mobile_eboard.py, mobile_lichess.py, mobile_play.py,
// mobile_record.py).
package com.blunderprint.app

import org.json.JSONObject

/** The Pegasus's status line: its words, whether it is connected, and whether a board was remembered. */
data class EboardStatus(val line: String, val connected: Boolean, val known: Boolean)

/** One button of a settings card: its id and its label. */
data class CardButton(val id: String, val label: String)

/** The Electronic board card of Settings: its words, its state, the address it knows and its buttons. */
data class EboardSettings(
    val title: String,
    val description: String,
    val status: String,
    val connected: Boolean,
    val known: Boolean,
    val address: String,
    val buttons: List<CardButton>,
    val reconnectLine: String,
)

/** The Bluetooth session with the Pegasus: service and characteristic ids, the commands in hex, and the timings in ms. */
data class EboardSession(
    val service: String,
    val rx: String,
    val tx: String,
    val cccd: String,
    val key: String,
    val afterKeyMs: Long,
    val start: List<String>,
    val dump: String,
    val dumpTries: Int,
    val dumpEveryMs: Long,
    val battery: String,
    val batteryEveryS: Long,
    val ledsOff: String,
    val settleMs: Long,
)

/** What the core made of one notification: whether the position came, whether a move may be complete, and lights. */
data class EboardFeed(val dumped: Boolean, val settle: Boolean, val leds: String, val status: String)

/** The move the board made (UCI, "" for none), with the lights to write and the status line. */
data class EboardDetect(val move: String, val leds: String, val status: String)

/** The lights for a position (hex, "" for none) and the status line. */
data class EboardLeds(val leds: String, val status: String)

/** The Chess.com hand-off: its banner, its button, and whether the board is handed off. */
data class EboardHandoff(val banner: String, val button: String, val on: Boolean)

/** The Lichess card of Settings, and the Train › Play setup's sign-in state. */
data class LichessSettings(
    val title: String,
    val text: String,
    val connected: Boolean,
    val canPlay: Boolean,
    val waiting: Boolean,
    val buttons: List<CardButton>,
)

/** One poll of the sign-in: the card's words, whether the sign-in is done, and its error ("" for none). */
data class LichessPoll(val settings: LichessSettings, val done: Boolean, val error: String)

/** A text with its button: the sign-in need and the game to resume. */
data class PlayPrompt(val text: String, val button: String)

/** An opponent choice of the setup: its id ("seek", "friend" or "ai") and label. */
data class PlayOpponent(val id: String, val label: String)

/** A colour choice of the setup: its id and label. */
data class PlayColour(val id: String, val label: String)

/** The start button's label for each opponent. */
data class PlayButtons(val seek: String, val friend: String, val ai: String)

/** The Play on Chess.com row: its title, text and button. */
data class PlayChessCom(val title: String, val text: String, val button: String)

/** The Train › Play setup: the sign-in and resume cards, the choices and the start buttons. */
data class PlaySetup(
    val signedIn: Boolean,
    val canPlay: Boolean,
    val need: PlayPrompt?,
    val resume: PlayPrompt?,
    val title: String,
    val text: String,
    val opponents: List<PlayOpponent>,
    val clocks: List<String>,
    val defaultClock: String,
    val colours: List<PlayColour>,
    val buttons: PlayButtons,
    val chessCom: PlayChessCom,
)

/** One player of a game: the name, the clock text, and whether the clock is under 60 s. */
data class PlayPerson(val name: String, val clock: String, val low: Boolean)

/** A draw or take-back offer: its text, its two buttons and its kind ("draw" or "takeback"). */
data class PlayOffer(val text: String, val accept: String, val decline: String, val kind: String)

/** A button under the game: its id ("draw", "resign", "abort", "claim" or "website"), label and whether it is enabled. */
data class PlayAction(val id: String, val label: String, val enabled: Boolean)

/** The game's end: its result, its words, and the id of the game in Games (null when it isn't there). */
data class PlayOver(val result: String, val text: String, val gameId: Int?)

/** The foreground notification's words while the game runs. */
data class PlayNotice(val title: String, val text: String)

/**
 * The Play answer: a state ("idle", "waiting", "playing" or "over") with its words, the board, the two players, the
 * status line, an offer, the buttons, the result, the notification and the website. [error] is the words of a failed start.
 */
data class PlayView(
    val state: String,
    val waitingText: String,
    val board: Board?,
    val me: PlayPerson?,
    val opp: PlayPerson?,
    val status: Spans,
    val offer: PlayOffer?,
    val buttons: List<PlayAction>,
    val over: PlayOver?,
    val notification: PlayNotice?,
    val url: String,
    val error: String?,
)

/** The buttons of a settings card, in the core's order. */
private fun JSONObject.cardButtons(key: String = "buttons"): List<CardButton> =
    optJSONArray(key).objects().map { b -> CardButton(id = b.optString("id"), label = b.optString("label")) }

/** The player under [key] of a game view, or null when the key is missing. */
private fun JSONObject.person(key: String): PlayPerson? = optJSONObject(key)?.let { p ->
    PlayPerson(name = p.optString("name"), clock = p.optString("clock"), low = p.optBoolean("low"))
}

/** The prompt under [key] (a text and its button), or null when the key is missing or null. */
private fun JSONObject.prompt(key: String): PlayPrompt? = optJSONObject(key)?.let { p ->
    PlayPrompt(text = p.optString("text"), button = p.optString("button"))
}

/** The Pegasus's status line. */
internal fun parseEboardStatus(json: String): EboardStatus {
    val o = JSONObject(json)
    return EboardStatus(line = o.optString("line"), connected = o.optBoolean("connected"), known = o.optBoolean("known"))
}

/** The Electronic board card. */
internal fun parseEboardSettings(json: String): EboardSettings {
    val o = JSONObject(json)
    return EboardSettings(
        title = o.optString("title"),
        description = o.optString("description"),
        status = o.optString("status"),
        connected = o.optBoolean("connected"),
        known = o.optBoolean("known"),
        address = o.optString("address"),
        buttons = o.cardButtons(),
        reconnectLine = o.optString("reconnect_line"),
    )
}

/** The session the Pegasus is set up with. */
internal fun parseEboardSession(json: String): EboardSession {
    val o = JSONObject(json)
    return EboardSession(
        service = o.optString("service"),
        rx = o.optString("rx"),
        tx = o.optString("tx"),
        cccd = o.optString("cccd"),
        key = o.optString("key"),
        afterKeyMs = o.optLong("after_key_ms"),
        start = o.optJSONArray("start").strings(),
        dump = o.optString("dump"),
        dumpTries = o.optInt("dump_tries"),
        dumpEveryMs = o.optLong("dump_every_ms"),
        battery = o.optString("battery"),
        batteryEveryS = o.optLong("battery_every_s"),
        ledsOff = o.optString("leds_off"),
        settleMs = o.optLong("settle_ms"),
    )
}

/** What one notification made. */
internal fun parseEboardFeed(json: String): EboardFeed {
    val o = JSONObject(json)
    return EboardFeed(
        dumped = o.optBoolean("dumped"),
        settle = o.optBoolean("settle"),
        leds = o.optString("leds"),
        status = o.optString("status"),
    )
}

/** The move the board made after it settled. */
internal fun parseEboardDetect(json: String): EboardDetect {
    val o = JSONObject(json)
    return EboardDetect(move = o.optString("move"), leds = o.optString("leds"), status = o.optString("status"))
}

/** The lights of a position. */
internal fun parseEboardLeds(json: String): EboardLeds {
    val o = JSONObject(json)
    return EboardLeds(leds = o.optString("leds"), status = o.optString("status"))
}

/** The Chess.com hand-off's words. */
internal fun parseEboardHandoff(json: String): EboardHandoff {
    val o = JSONObject(json)
    return EboardHandoff(banner = o.optString("banner"), button = o.optString("button"), on = o.optBoolean("on"))
}

/** The Lichess card. */
internal fun parseLichessSettings(json: String): LichessSettings {
    val o = JSONObject(json)
    return LichessSettings(
        title = o.optString("title"),
        text = o.optString("text"),
        connected = o.optBoolean("connected"),
        canPlay = o.optBoolean("can_play"),
        waiting = o.optBoolean("waiting"),
        buttons = o.cardButtons(),
    )
}

/** One poll of the sign-in: the card, and whether it is done with [LichessPoll.error]. */
internal fun parseLichessPoll(json: String): LichessPoll {
    val o = JSONObject(json)
    return LichessPoll(settings = parseLichessSettings(json), done = o.optBoolean("done"), error = o.optString("error"))
}

/** The Train › Play setup. */
internal fun parsePlaySetup(json: String): PlaySetup {
    val o = JSONObject(json)
    val buttons = o.optJSONObject("buttons") ?: JSONObject()
    val chessCom = o.optJSONObject("chesscom") ?: JSONObject()
    return PlaySetup(
        signedIn = o.optBoolean("signed_in"),
        canPlay = o.optBoolean("can_play"),
        need = o.prompt("need"),
        resume = o.prompt("resume"),
        title = o.optString("title"),
        text = o.optString("text"),
        opponents = o.optJSONArray("opponents").objects().map { p ->
            PlayOpponent(id = p.optString("id"), label = p.optString("label"))
        },
        clocks = o.optJSONArray("clocks").strings(),
        defaultClock = o.optString("default_clock"),
        colours = o.optJSONArray("colours").objects().map { c ->
            PlayColour(id = c.optString("id"), label = c.optString("label"))
        },
        buttons = PlayButtons(
            seek = buttons.optString("seek"),
            friend = buttons.optString("friend"),
            ai = buttons.optString("ai"),
        ),
        chessCom = PlayChessCom(
            title = chessCom.optString("title"),
            text = chessCom.optString("text"),
            button = chessCom.optString("button"),
        ),
    )
}

/** A game's view: the state, the board, the players, the status, the offer, the buttons and the end. */
internal fun parsePlayView(json: String): PlayView {
    val o = JSONObject(json)
    return PlayView(
        state = o.optString("state"),
        waitingText = o.optString("waiting_text"),
        board = o.board(),
        me = o.person("me"),
        opp = o.person("opp"),
        status = o.optJSONArray("status").pairs(),
        offer = o.optJSONObject("offer")?.let { f ->
            PlayOffer(
                text = f.optString("text"),
                accept = f.optString("accept"),
                decline = f.optString("decline"),
                kind = f.optString("kind"),
            )
        },
        buttons = o.optJSONArray("buttons").objects().map { b ->
            PlayAction(id = b.optString("id"), label = b.optString("label"), enabled = b.optBoolean("enabled"))
        },
        over = o.optJSONObject("over")?.let { x ->
            PlayOver(
                result = x.optString("result"),
                text = x.optString("text"),
                gameId = if (x.isNull("game_id")) null else x.optInt("game_id"),
            )
        },
        notification = o.optJSONObject("notification")?.let { n ->
            PlayNotice(title = n.optString("title"), text = n.optString("text"))
        },
        url = o.optString("url"),
        error = errorOf(o),
    )
}

/** The start button's label and whether it is enabled. */
data class RecordStart(val label: String, val enabled: Boolean)

/**
 * The start screen of a recording: the title, the side ([sides] by id, and the chosen [side]), the opponent's name,
 * the [waiting] line ("" when the board shows the start position), the start button, the lights and the no-board card.
 */
data class RecordStartView(
    val title: String = "",
    val sides: List<Choice> = emptyList(),
    val side: String = "",
    val opponent: String = "",
    val waiting: String = "",
    val start: RecordStart = RecordStart(label = "", enabled = false),
    val leds: String = "",
    val noBoard: NoBoard? = null,
    val problem: Problem? = null,
)

/** One button under a game being recorded: its id ("takeback" or "end"), label and whether it is enabled. */
data class RecordButton(val id: String, val label: String, val enabled: Boolean)

/** A game being recorded: its board, its moves (numbered SAN), its status line, its buttons and the lights. */
data class RecordView(
    val board: Board? = null,
    val moves: List<String> = emptyList(),
    val status: String = "",
    val buttons: List<RecordButton> = emptyList(),
    val leds: String = "",
    val problem: Problem? = null,
)

/** The end of a recording: the dialog's title, its results (ids "1-0", "1/2-1/2", "0-1" or "*"), and its buttons. */
data class RecordEndView(
    val title: String = "",
    val results: List<Choice> = emptyList(),
    val save: String = "",
    val keep: String = "",
    val problem: Problem? = null,
)

/** The saved card: its words, the game's id in Games (null when it isn't there) and its buttons ("open" or "train"). */
data class RecordSavedView(
    val title: String = "",
    val text: String = "",
    val gameId: Int? = null,
    val buttons: List<Choice> = emptyList(),
    val problem: Problem? = null,
)

/** The start screen of a recording. */
internal fun parseRecordStart(json: String): RecordStartView {
    val o = JSONObject(json)
    val start = o.optJSONObject("start") ?: JSONObject()
    return RecordStartView(
        title = o.optString("title"),
        sides = o.choices("sides"),
        side = o.optString("side"),
        opponent = o.optString("opponent"),
        waiting = o.optString("waiting"),
        start = RecordStart(label = start.optString("label"), enabled = start.optBoolean("enabled")),
        leds = o.optString("leds"),
        noBoard = o.noBoard(),
        problem = o.failedCall(),
    )
}

/** A game being recorded: its board, moves, status and buttons. */
internal fun parseRecord(json: String): RecordView {
    val o = JSONObject(json)
    return RecordView(
        board = o.board(),
        moves = o.optJSONArray("moves").strings(),
        status = o.optString("status"),
        buttons = o.optJSONArray("buttons").objects().map { b ->
            RecordButton(id = b.optString("id"), label = b.optString("label"), enabled = b.optBoolean("enabled"))
        },
        leds = o.optString("leds"),
        problem = o.failedCall(),
    )
}

/** The end of a recording: the dialog's title, results and buttons. */
internal fun parseRecordEnd(json: String): RecordEndView {
    val o = JSONObject(json)
    return RecordEndView(
        title = o.optString("title"),
        results = o.choices("results"),
        save = o.optString("save"),
        keep = o.optString("keep"),
        problem = o.failedCall(),
    )
}

/** The saved card of a recording: its words, the game's id and its buttons. */
internal fun parseRecordSaved(json: String): RecordSavedView {
    val o = JSONObject(json)
    return RecordSavedView(
        title = o.optString("title"),
        text = o.optString("text"),
        gameId = o.optIntOrNull("game_id"),
        buttons = o.choices("buttons"),
        problem = o.failedCall(),
    )
}
