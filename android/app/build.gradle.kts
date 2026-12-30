plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "pl.us100.marketradar"
    compileSdk = 35

    defaultConfig {
        applicationId = "pl.us100.marketradar"
        minSdk = 26
        targetSdk = 35
        versionCode = 19
        versionName = "1.17"
    }

    // Stały klucz podpisu: plik keystore poza repozytorium (zmienne środowiskowe RADAR_KEYSTORE_*).
    // Bez tych zmiennych używany jest lokalny klucz debug (tylko do testów).
    val ksPath = System.getenv("RADAR_KEYSTORE_PATH")
    signingConfigs {
        create("radar") {
            if (!ksPath.isNullOrBlank()) {
                storeFile = file(ksPath)
                storePassword = System.getenv("RADAR_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("RADAR_KEY_ALIAS") ?: "us100radar"
                keyPassword = System.getenv("RADAR_KEY_PASSWORD") ?: System.getenv("RADAR_KEYSTORE_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = if (!ksPath.isNullOrBlank()) signingConfigs.getByName("radar") else signingConfigs.getByName("debug")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        compose = true
    }
    packaging {
        resources.excludes += "/META-INF/{AL2.0,LGPL2.1}"
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")

    implementation(platform("androidx.compose:compose-bom:2024.12.01"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-graphics")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")

    implementation("androidx.glance:glance-appwidget:1.1.1")
    implementation("androidx.work:work-runtime-ktx:2.10.0")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
}
