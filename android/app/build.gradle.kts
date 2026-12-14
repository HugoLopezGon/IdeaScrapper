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
    // The web app in /app is bundled as-is: no data, no secrets inside the APK.
    sourceSets["main"].assets.srcDirs("../../app")
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

dependencies {
    implementation("androidx.webkit:webkit:1.12.1")
}
