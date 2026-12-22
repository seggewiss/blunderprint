package com.blunderprint.app.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.blunderprint.app.CoachReview

/**
 * The coach's review to read, on the phone only: the title and the date, the headline, the assessment, the weaknesses
 * in order, this week's box, the suggested plan changes with their state (they are applied on the PC, so there are no
 * buttons), the training phase and the resources. A resource with a link opens it in the browser. The older reviews
 * are listed at the end: a tap calls [onOlder] with that review's id. [onBack] returns to Progress. [review] is null
 * while it loads.
 */
@Composable
fun CoachReviewScreen(
    review: CoachReview?,
    onBack: () -> Unit,
    onOlder: (String) -> Unit,
) {
    val context = LocalContext.current
    Scaffold(containerColor = BackgroundColor) { padding ->
        Column(
            Modifier
                .fillMaxSize()
                .padding(padding)
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            BackBar(title = review?.title?.takeIf { it.isNotEmpty() } ?: "Coach's review", backLabel = "Back", onBack = onBack)
            if (review == null) {
                Box(Modifier.fillMaxWidth().padding(top = 48.dp), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(color = ProgressColor)
                }
            } else {
                review.problem?.let { problem ->
                    Card { Text(problem.text, fontSize = 14.sp, color = CriticalTextColor) }
                }
                Text(review.date, fontSize = 13.sp, color = Text2Color)
                if (review.headline.isNotEmpty()) {
                    Text(review.headline, fontSize = 22.sp, fontWeight = FontWeight.Bold, color = TextColor)
                }
                review.assessment.forEach { paragraph ->
                    Text(spansText(paragraph), fontSize = 15.sp, color = TextColor)
                }
                if (review.weaknesses.isNotEmpty()) {
                    SectionLabel("What costs you the most points")
                    review.weaknesses.forEach { weakness ->
                        Card {
                            Text(
                                "${weakness.n}. ${weakness.title}",
                                fontSize = 15.sp,
                                fontWeight = FontWeight.Bold,
                                color = TextColor,
                            )
                            Text(weakness.evidence, fontSize = 13.sp, color = Text2Color)
                            Text(weakness.fix, fontSize = 14.sp, color = TextColor)
                        }
                    }
                }
                review.week?.let { week ->
                    Card(background = AccentSoftColor, border = AccentLineColor) {
                        SectionLabel(week.title)
                        Text(week.focus, fontSize = 15.sp, color = TextColor)
                        Text(week.theme, fontSize = 13.sp, color = Text2Color)
                    }
                }
                review.changes?.let { changes ->
                    SectionLabel(changes.title)
                    changes.rows.forEach { row ->
                        Card {
                            Text(row.summary, fontSize = 15.sp, fontWeight = FontWeight.Bold, color = TextColor)
                            Text(row.reason, fontSize = 14.sp, color = Text2Color)
                            if (row.detail.isNotEmpty()) Text(row.detail, fontSize = 13.sp, color = Text2Color)
                            Text(row.state, fontSize = 13.sp, color = Text2Color)
                        }
                    }
                }
                review.phase?.let { phase ->
                    SectionLabel(phase.title)
                    Card { Text(phase.text, fontSize = 15.sp, color = TextColor) }
                }
                review.resources?.let { resources ->
                    SectionLabel(resources.title)
                    resources.rows.forEach { row ->
                        Card(
                            modifier = if (row.url.isEmpty()) {
                                Modifier
                            } else {
                                Modifier.clickable(role = Role.Button) { openWebsite(context, row.url) }
                            },
                        ) {
                            Text(row.title, fontSize = 15.sp, fontWeight = FontWeight.Bold, color = TextColor)
                            if (row.text.isNotEmpty()) Text(row.text, fontSize = 13.sp, color = Text2Color)
                        }
                    }
                }
                if (review.older.isNotEmpty()) {
                    SectionLabel("Older reviews")
                    review.older.forEach { older ->
                        Card(modifier = Modifier.clickable(role = Role.Button) { onOlder(older.uid) }) {
                            Text(
                                "${older.date} · ${older.headline}",
                                fontSize = 15.sp,
                                color = TextColor,
                            )
                        }
                    }
                }
            }
        }
    }
}
