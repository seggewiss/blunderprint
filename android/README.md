# Blunderprint on Android

This is the Android app for Blunderprint. This first version joins your library and shows Today.
Later pull requests add more. See docs/sync.md for the plan.

The app runs the same Python core as the desktop app. The core lives in `../src`. Chaquopy copies it
into the app at build time. The Qt screens stay out.

## Build

`python tools/build_android.py` builds the app on Windows. It copies `android/` and `src/` to a work
folder outside Documents. Controlled Folder Access stops Gradle from writing in Documents. The script
runs Gradle with the Java runtime that comes with Android Studio.

The Android SDK needs Platform 37.2 and Build-Tools 37.0.0, because Compose 2026.12 compiles against
Android 37.2. The app still runs from Android 8. The new SDK tool names its packages with `/`:

    sdkmanager platforms/android-37.2 build-tools/37.0.0

`python tools/build_android.py --install` puts the debug build on a phone with USB debugging on.
By hand, from the work folder:

    adb install -r app\build\outputs\apk\debug\app-debug.apk

## Release key

Make the key once with keytool. Keep the key file outside the repo. Never commit it.

Then put these four properties in `~/.gradle/gradle.properties`:

    blunderprintStoreFile=C:/path/outside/the/repo/blunderprint.jks
    blunderprintStorePassword=...
    blunderprintKeyAlias=...
    blunderprintKeyPassword=...

Without them, the release build stays unsigned. The key stays on the PC that builds.
