package com.blunderprint.app

import android.app.Application

/** The app process. Starts the Python core once. */
class App : Application() {
    override fun onCreate() {
        super.onCreate()
        Core.init(this)
    }
}
