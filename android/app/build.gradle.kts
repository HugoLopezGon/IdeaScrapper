plugins {
    id("com.android.application")
}

val build = (System.getenv("GITHUB_RUN_NUMBER") ?: "1").toInt()

android {
    namespace = "io.github.hugolopezgon.ideascrapper"
    compileSdk = 35
    defaultConfig {
        applicationId = "io.github.hugolopezgon.ideascrapper"
        minSdk = 24
        targetSdk = 35
        versionCode = build
        versionName = "2.0.$build"
    }
    // Stable signature: the keystore lives in the PRIVATE data repo (never in this public repo),
    // so every new APK installs over the previous one. Local builds fall back to debug signing.
    val ks = System.getenv("KEYSTORE_FILE")
    signingConfigs {
        if (ks != null) create("stable") {
            storeFile = file(ks)
            storePassword = System.getenv("KEYSTORE_PASSWORD")
            keyAlias = "ideascrapper"
            keyPassword = System.getenv("KEYSTORE_PASSWORD")
        }
    }
    buildTypes {
        getByName("release") {
            isMinifyEnabled = false
            signingConfig = if (ks != null) signingConfigs.getByName("stable") else signingConfigs.getByName("debug")
        }
    }
    // Offline fallback only: the live UI is loaded from GitHub Pages. No data, no secrets inside the APK.: no data, no secrets inside the APK.
    sourceSets["main"].assets.srcDirs("../../app")
    lint { checkReleaseBuilds = false }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

dependencies {
    implementation("androidx.webkit:webkit:1.12.1")
}
