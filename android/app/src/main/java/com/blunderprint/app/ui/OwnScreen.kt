package com.blunderprint.app.ui

import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.background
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
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.OwnNav
import com.blunderprint.app.OwnRow
import com.blunderprint.app.OwnView
import com.blunderprint.app.R

/**
 * An exercise on your own games: Play it out, What's hanging? or Where did it go wrong?. The core says what there is:
 * a board (to move on, or to tap squares of), its words, steps through a game, rows and buttons, each with an id that
 * goes back to it ([onButton], [onRow]). [view] is null while it loads.
 */
@Composable
fun OwnScreen(
    view: OwnView?,
    onBack: () -> Unit,
    onMove: (String) -> Unit,
    onSquare: (String) -> Unit,
    onButton: (String) -> Unit,
    onRow: (String) -> Unit,
    boardLine: String? = null,
    onBoardLine: () -> Unit = {},
) {
    Column(Modifier.fillMaxSize().safeDrawingPadding()) {
        BackBar(title = view?.title.orEmpty(), backLabel = view?.back.orEmpty(), onBack = onBack)
        if (view == null) {
            Box(Modifier.fillMaxWidth().padding(top = 48.dp), contentAlignment = Alignment.Center) {
                CircularProgressIndicator(color = ProgressColor)
            }
            return@Column
        }
        view.board?.let { board ->
            Column(Modifier.padding(horizontal = 16.dp)) {
                if (view.tap) {
                    SquareBoard(board = board, onSquare = onSquare)
                } else {
                    ChessBoard(board = board, onMove = onMove, interactive = board.legal.isNotEmpty())
                }
            }
            view.nav?.let { nav -> NavRow(nav = nav, onButton = onButton) }
        }
        if (view.follow) boardLine?.let { PegasusLine(line = it, onClick = onBoardLine) }
        // Another step of the exercise starts at the top again; a flag or a tapped piece doesn't scroll.
        val scroll = remember(view.back, view.top, view.heading, view.nav == null) { ScrollState(0) }
        Column(
            Modifier
                .weight(1f)
                .verticalScroll(scroll)
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            view.problem?.let { Text(it, fontSize = 14.sp, color = CriticalTextColor) }
            if (view.top.isNotEmpty()) Text(view.top, fontSize = 13.sp, color = Text2Color)
            if (view.heading.isNotEmpty()) {
                Text(view.heading, fontSize = 18.sp, fontWeight = FontWeight.Bold, color = TextColor)
            }
            if (view.text.isNotEmpty()) Text(spansText(view.text), fontSize = 14.sp, color = TextColor)
            // Beside a board the buttons come first, so they stay in reach; a list's button follows its words too.
            view.buttons.forEach { button ->
                if (button.primary) {
                    PrimaryButton(text = button.label, enabled = button.enabled, onClick = { onButton(button.id) })
                } else {
                    SecondaryButton(text = button.label, enabled = button.enabled, onClick = { onButton(button.id) })
                }
            }
            view.rows.forEach { row -> OwnRowBox(row = row, onRow = onRow) }
            if (view.message.isNotEmpty()) Text(view.message, fontSize = 14.sp, color = Text2Color)
        }
    }
}

/** The steps through a game: back, forward and the move on the board. */
@Composable
private fun NavRow(nav: OwnNav, onButton: (String) -> Unit) {
    Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        IconButton(onClick = { onButton("nav_back") }, enabled = nav.back, modifier = Modifier.size(48.dp)) {
            Icon(
                painter = painterResource(R.drawable.ic_chevron_left),
                contentDescription = "Back one move",
                tint = if (nav.back) TextColor else BorderColor,
            )
        }
        IconButton(onClick = { onButton("nav_forward") }, enabled = nav.forward, modifier = Modifier.size(48.dp)) {
            Icon(
                painter = painterResource(R.drawable.ic_chevron_right),
                contentDescription = "Forward one move",
                tint = if (nav.forward) TextColor else BorderColor,
            )
        }
        Text(
            nav.label,
            fontSize = 16.sp,
            fontWeight = FontWeight.Bold,
            color = TextColor,
            modifier = Modifier.weight(1f).padding(start = 8.dp),
        )
    }
}

/** One row: its title and its line in the line's colour. A row without a key can't be tapped. */
@Composable
private fun OwnRowBox(row: OwnRow, onRow: (String) -> Unit) {
    val base = Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp)).background(Surface2Color)
    Column(
        (if (row.key.isEmpty()) base else base.clickable(role = Role.Button, onClick = { onRow(row.key) }))
            .padding(horizontal = 12.dp, vertical = 10.dp),
        verticalArrangement = Arrangement.spacedBy(3.dp),
    ) {
        Text(row.title, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = TextColor)
        Text(row.line, fontSize = 13.sp, color = styleColor(row.style) ?: Text2Color)
    }
}
