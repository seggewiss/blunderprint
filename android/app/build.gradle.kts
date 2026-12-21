plugins {
    // AGP 9 compiles Kotlin itself, so there is no kotlin-android plugin.
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
    id("com.chaquo.python")
}

// The app's version is the core's version, so the phone app and the desktop never disagree.
val coreInit = rootProject.file("../src/blunderprint/__init__.py")
val coreVersion = Regex("__version__\\s*=\\s*\"(\\d+)\\.(\\d+)\\.(\\d+)\"").find(coreInit.readText())
    ?.destructured ?: throw GradleException("No __version__ in $coreInit")
val (coreMajor, coreMinor, corePatch) = coreVersion

// The release key stays on the PC that builds. android/README.md says how to make it.
val releaseStoreFile = providers.gradleProperty("blunderprintStoreFile").orNull
val releaseStorePassword = providers.gradleProperty("blunderprintStorePassword").orNull
val releaseKeyAlias = providers.gradleProperty("blunderprintKeyAlias").orNull
val releaseKeyPassword = providers.gradleProperty("blunderprintKeyPassword").orNull
val hasReleaseKey = listOf(releaseStoreFile, releaseStorePassword, releaseKeyAlias, releaseKeyPassword)
    .all { it != null }

android {
    namespace = "com.blunderprint.app"
    // Compose 2026.12 needs Android 37.2's APIs to compile against. The app still runs from Android 8 (minSdk).
    compileSdk {
        version = release(37) { minorApiLevel = 2 }
    }
    buildToolsVersion = "37.0.0"

    defaultConfig {
        applicationId = "com.blunderprint.app"
        minSdk = 26
        targetSdk = 36
        versionCode = coreMajor.toInt() * 10000 + coreMinor.toInt() * 100 + corePatch.toInt()
        versionName = "$coreMajor.$coreMinor.$corePatch"
        ndk {
            abiFilters += listOf("arm64-v8a")
        }
    }

    signingConfigs {
        if (hasReleaseKey) {
            create("release") {
                storeFile = file(releaseStoreFile!!)
                storePassword = releaseStorePassword
                keyAlias = releaseKeyAlias
                keyPassword = releaseKeyPassword
            }
        }
    }

    buildTypes {
        release {
            // Without the four properties the release build stays unsigned.
            if (hasReleaseKey) signingConfig = signingConfigs.getByName("release")
        }
    }

    buildFeatures {
        compose = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    packaging {
        jniLibs {
            // Stockfish and lc0 are programs, shipped as lib*.so so Android unpacks them where an app may start them.
            useLegacyPackaging = true
        }
    }
}

chaquopy {
    defaultConfig {
        version = "3.12"
        // CI finds python3.12 on PATH. This PC passes -PbuildPython (see tools/build_android.py).
        providers.gradleProperty("buildPython").orNull?.let { buildPython(it) }
        pip {
            install("chess==2.0.0")
        }
    }
    sourceSets {
        getByName("main") {
            // The desktop app's core, copied in at build time. The Qt screens stay out.
            srcDir("../../src")
            exclude("blunderprint/ui/**")
        }
    }
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2026.12.00"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.activity:activity-compose:1.13.1")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.11.1")
    implementation("androidx.work:work-runtime-ktx:2.12.0")
    implementation("com.google.android.gms:play-services-code-scanner:16.1.0")

    // The real org.json for JVM unit tests: Android's copy is a stub there.
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20261213")
}
