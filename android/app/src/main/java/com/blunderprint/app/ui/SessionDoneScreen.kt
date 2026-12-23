package com.blunderprint.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.SessionDone

/**
 * The Session done screen: the heading ("Session done", or "Session ended" after ×), the summary of what was
 * answered, the card of your mistakes put right (or the words when nothing was solved), and the logged line. [moreLabel] ("5 more") with [onMore] is offered after a free puzzle session.
 */
@Composable
fun SessionDoneScreen(
    done: SessionDone,
    moreLabel: String?,
    onMore: () -> Unit,
    onBack: () -> Unit,
) {
    Column(
        Modifier
            .fillMaxSize()
            .safeDrawingPadding()
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Spacer(Modifier.weight(1f))
        Text(done.heading, fontSize = 22.sp, fontWeight = FontWeight.Bold, color = TextColor)
        if (done.summary.isNotEmpty()) {
            Text(done.summary, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = TextColor)
        }
        done.praise?.let { praise ->
            Card(background = GoodSoftColor, border = GoodLineColor) {
                Text(praise.title, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextColor)
                Text(praise.text, fontSize = 14.sp, color = TextColor)
            }
        }
        if (done.noneSolved.isNotEmpty()) {
            Text(done.noneSolved, fontSize = 15.sp, color = TextColor)
        }
        if (done.logged.isNotEmpty()) {
            Text(done.logged, fontSize = 15.sp, color = Text2Color)
        }
        Spacer(Modifier.weight(1f))
        if (moreLabel != null) {
            SecondaryButton(text = moreLabel, onClick = onMore)
        }
        PrimaryButton(text = "Back to Today", onClick = onBack)
    }
}
