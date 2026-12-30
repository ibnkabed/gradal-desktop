import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
}

// Gradal Scan for Android: the same app as ios/GradalScan. The release key is the author's, never in this repository.
val sign = Properties().apply {
    val f = rootProject.file("../../../signing/keystore.properties")
    if (f.exists()) f.inputStream().use { load(it) }
}

// The layouts are the repository's shared/ files, the same ones the computer prints from.
val layoutAssets = layout.buildDirectory.dir("generated/layoutAssets").get().asFile
val copyLayout by tasks.registering(Copy::class) {
    from(rootProject.file("../shared/sheet-layouts.json"), rootProject.file("../shared/paper-layout.json"))
    into(layoutAssets)
}

// versionCode grows by itself: the base below plus the number of commits, so new content always gets a new number.
// versionName is raised by hand when features or fixes change.
fun gitText(vararg args: String): String? = runCatching {
    providers.exec {
        workingDir(rootDir)
        commandLine("git", *args)
        isIgnoreExitValue = true
    }.standardOutput.asText.get().trim()
}.getOrNull()
val commitCount = gitText("rev-list", "--count", "HEAD")?.toIntOrNull() ?: 0

// A release APK is built from committed code only: uncommitted changes would share the last build's number.
if (gradle.startParameter.taskNames.any { it.contains("Release") }) {
    require(commitCount > 0) { "The Git history is needed to number a release build." }
    require(gitText("status", "--porcelain", "--untracked-files=no") == "") { "Commit the changes first, then build the release APK." }
}

android {
    namespace = "com.ibnkabed.gradalscan"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.ibnkabed.gradalscan"
        minSdk = 26
        targetSdk = 36
        versionCode = 1 + commitCount     // the base is never lowered
        versionName = "1.1.4"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    signingConfigs {
        create("release") {
            if (sign.getProperty("storeFile") != null) {
                storeFile = rootProject.file("../../../signing/ibnkabed-release.jks")
                storePassword = sign.getProperty("storePassword")
                keyAlias = sign.getProperty("keyAlias")
                keyPassword = sign.getProperty("keyPassword")
            }
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"))
            signingConfig = signingConfigs.getByName("release")
        }
    }

    sourceSets["main"].assets.srcDir(layoutAssets)

    buildFeatures {
        compose = true
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

tasks.named("preBuild") { dependsOn(copyLayout) }

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2026.06.01")
    implementation(composeBom)
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.activity:activity-compose:1.12.4")
    implementation("androidx.core:core-ktx:1.17.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.10.2")
    implementation("com.google.zxing:core:3.5.3")          // reads the computer's link code
    val camerax = "1.5.1"
    implementation("androidx.camera:camera-core:$camerax")
    implementation("androidx.camera:camera-camera2:$camerax")
    implementation("androidx.camera:camera-lifecycle:$camerax")
    implementation("androidx.camera:camera-view:$camerax")

    androidTestImplementation(composeBom)
    androidTestImplementation("androidx.compose.ui:ui-test-junit4")
    androidTestImplementation("androidx.test.ext:junit:1.3.0")
    androidTestImplementation("androidx.test:runner:1.7.0")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}
