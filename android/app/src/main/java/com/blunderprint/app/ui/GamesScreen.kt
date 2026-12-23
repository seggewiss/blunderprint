package com.blunderprint.app.ui

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.GameActions
import com.blunderprint.app.GameRow
import com.blunderprint.app.GamesList

/**
 * The Games place: the list of your games with the filter ([list] filters), the search field and the count and
 * waiting lines. A tap opens a game ([onOpen]); a long press opens its actions sheet ([onActions] with the row's id,
 * and [actions] once loaded). [syncing] shows "Syncing…" on Sync games. The toast of a sync or an action is
 * shown in a snackbar, then [onToastShown] clears it. [list] is null while loading.
 */
@OptIn(ExperimentalMaterial3Api::class, ExperimentalFoundationApi::class)
@Composable
fun GamesScreen(
    list: GamesList?,
    query: String,
    syncing: Boolean,
    toast: String?,
    actions: GameActions?,
    listState: LazyListState,
    onShow: (String) -> Unit,
    onQuery: (String) -> Unit,
    onSync: () -> Unit,
    onOpen: (Int) -> Unit,
    onActions: (Int) -> Unit,
    onAction: (String) -> Unit,
    onDismissActions: () -> Unit,
    onToastShown: () -> Unit,
    onToday: () -> Unit,
    onTrain: () -> Unit,
    onProgress: () -> Unit,
    onPlan: () -> Unit,
) {
    val snackbar = remember { SnackbarHostState() }
    LaunchedEffect(toast) {
        val message = toast ?: return@LaunchedEffect
        snackbar.showSnackbar(message)
        onToastShown()
    }

    Scaffold(
        containerColor = BackgroundColor,
        snackbarHost = { SnackbarHost(snackbar) },
        bottomBar = {
            PlacesBar(
                selected = Place.GAMES,
                onToday = onToday,
                onTrain = onTrain,
                onGames = {},
                onProgress = onProgress,
                onPlan = onPlan,
            )
        },
    ) { padding ->
        LazyColumn(
            state = listState,
            modifier = Modifier.fillMaxSize().padding(padding),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            item {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text(
                        list?.title.orEmpty(),
                        fontSize = 24.sp,
                        fontWeight = FontWeight.Bold,
                        color = TextColor,
                        modifier = Modifier.weight(1f),
                    )
                    TextButton(onClick = onSync, enabled = !syncing) {
                        Text(
                            if (syncing) "Syncing…" else "Sync games",
                            fontSize = 15.sp,
                            color = if (syncing) Text2Color else AccentTextColor,
                        )
                    }
                }
            }
            if (list == null) {
                item {
                    Box(Modifier.fillMaxWidth().padding(top = 48.dp), contentAlignment = Alignment.Center) {
                        CircularProgressIndicator(color = ProgressColor)
                    }
                }
            } else {
                item {
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        list.filters.forEach { filter ->
                            Segment(
                                label = filter.label,
                                selected = filter.selected,
                                onClick = { onShow(filter.id) },
                                modifier = Modifier.weight(1f),
                            )
                        }
                    }
                }
                item {
                    OutlinedTextField(
                        value = query,
                        onValueChange = onQuery,
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                        placeholder = { Text("Search opponent or opening", color = Text2Color) },
                        colors = fieldColors(),
                    )
                }
                item { Text(list.countLine, fontSize = 13.sp, color = Text2Color) }
                if (list.waitingLine.isNotEmpty()) {
                    item { Text(list.waitingLine, fontSize = 14.sp, color = TextColor) }
                }
                list.problem?.let { problem ->
                    item {
                        Card { Text(problem.text, fontSize = 14.sp, color = CriticalTextColor) }
                    }
                }
                items(list.rows, key = { it.id }) { row ->
                    GameRowItem(row = row, onOpen = { onOpen(row.id) }, onLongPress = { onActions(row.id) })
                }
                if (list.rows.isEmpty()) {
                    item {
                        val empty = list.empty
                        if (empty != null) {
                            Card {
                                Text(empty.title, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
                                Text(empty.text, fontSize = 14.sp, color = Text2Color)
                            }
                        } else if (query.isNotEmpty()) {
                            Card { Text("No games match \"$query\".", fontSize = 15.sp, color = TextColor) }
                        }
                    }
                }
            }
        }
    }

    actions?.let { sheet ->
        ModalBottomSheet(onDismissRequest = onDismissActions, containerColor = SurfaceColor) {
            Column(Modifier.fillMaxWidth().padding(start = 16.dp, end = 16.dp, bottom = 20.dp)) {
                Text(
                    sheet.title,
                    fontSize = 15.sp,
                    fontWeight = FontWeight.Bold,
                    color = TextColor,
                    modifier = Modifier.padding(bottom = 4.dp),
                )
                sheet.actions.forEach { action ->
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .defaultMinSize(minHeight = 48.dp)
                            .clickable(role = Role.Button, onClick = { onAction(action.id) }),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(action.label, fontSize = 15.sp, color = TextColor)
                    }
                }
            }
        }
    }
}

/**
 * One game of the list: the opponent and the result on the first line, the date and the details, then the
 * accuracy or "Not analysed", and the best thing in the game in green when something stands out. A dimmed game doesn't
 * count for training.
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun GameRowItem(row: GameRow, onOpen: () -> Unit, onLongPress: () -> Unit) {
    val shape = RoundedCornerShape(12.dp)
    Column(
        Modifier
            .fillMaxWidth()
            .alpha(if (row.dimmed) 0.55f else 1f)
            .clip(shape)
            .background(SurfaceColor, shape)
            .border(1.dp, LineColor, shape)
            .combinedClickable(onClick = onOpen, onLongClick = onLongPress)
            .padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(
                row.opponent,
                fontSize = 16.sp,
                fontWeight = FontWeight.Bold,
                color = TextColor,
                modifier = Modifier.weight(1f),
            )
            if (row.result.isNotEmpty()) {
                Text(
                    row.result,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = styleColor(row.resultStyle) ?: Text2Color,
                )
            }
        }
        Text(row.line2, fontSize = 13.sp, color = Text2Color)
        Text(row.line3, fontSize = 13.sp, color = Text2Color)
        if (row.good.isNotEmpty()) Text(row.good, fontSize = 13.sp, color = GoodTextColor)
    }
}

/** Opens [url] in the browser, or in the app that opens web links. */
fun openWebsite(context: Context, url: String) {
    context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
}
