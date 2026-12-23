package com.blunderprint.app.ui

import android.content.Context
import android.content.Intent
import android.net.Uri

/** Android's share sheet with the PGN as text, for mail, Drive or a chess app. */
fun sharePgn(context: Context, name: String, pgn: String) {
    val send = Intent(Intent.ACTION_SEND)
        .setType("text/plain")
        .putExtra(Intent.EXTRA_SUBJECT, name)
        .putExtra(Intent.EXTRA_TEXT, pgn)
    context.startActivity(Intent.createChooser(send, "Share PGN…"))
}

/** Opens [url] in the browser, or in the app that opens web links. */
fun openWebsite(context: Context, url: String) {
    context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
}

/** Opens the Chess.com app, or chess.com/play in the browser when the app isn't installed. */
fun openChessCom(context: Context) {
    val launch = context.packageManager.getLaunchIntentForPackage("com.chess")
    if (launch != null) {
        context.startActivity(launch)
    } else {
        openWebsite(context, "https://www.chess.com/play")
    }
}
