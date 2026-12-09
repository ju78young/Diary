plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.nurungji.weeklydiary"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.nurungji.weeklydiary"
        minSdk = 26
        targetSdk = 34
        versionCode = 41
        versionName = "1.5.8"

        ndk {
            // ML Kit OCR 네이티브 라이브러리가 커서(ABI당 6~11MB) 폰에서 쓰는 두 아키텍처만 넣는다
            abiFilters += listOf("arm64-v8a", "armeabi-v7a")
        }
    }

    buildFeatures {
        // 설정 화면의 앱 버전이 build.gradle.kts 의 versionName 을 그대로 쓰도록 (v1.2.3)
        buildConfig = true
    }

    buildTypes {
        debug {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("debug")
        }
        release {
            isMinifyEnabled = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }

    signingConfigs {
        // 디버그 키스토어 위치를 찾아 지정한다 — 기존 설치본을 덮어쓰려면 서명 키가 같아야 한다.
        // (NURUNGJI_KEYSTORE 환경변수 → $HOME/.android/debug.keystore → 워크스페이스 기본 경로 순서)
        getByName("debug") {
            val candidates = listOfNotNull(
                System.getenv("NURUNGJI_KEYSTORE"),
                System.getenv("HOME")?.let { "$it/.android/debug.keystore" },
                "/workspace/.android/debug.keystore"
            )
            val store = candidates.map { File(it) }.firstOrNull { it.exists() }
            if (store != null) {
                storeFile = store
                storePassword = "android"
                keyAlias = "androiddebugkey"
                keyPassword = "android"
                logger.lifecycle("디버그 서명 키: ${store.absolutePath}")
            } else {
                logger.warn("디버그 키스토어를 찾지 못했습니다 — 기본 서명을 사용합니다")
            }
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }

    packaging {
        resources.excludes += setOf("META-INF/DEPENDENCIES", "META-INF/LICENSE*", "META-INF/NOTICE*")
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.12.0")
    implementation("androidx.activity:activity-ktx:1.8.2")
    implementation("androidx.browser:browser:1.7.0")

    // 원터치 구글 계정 연결 (Android 네이티브 OAuth — Identity.getAuthorizationClient)
    implementation("com.google.android.gms:play-services-auth:21.2.0")

    // 앱 내 한국어 OCR (모델 내장 · 오프라인 동작)
    implementation("com.google.mlkit:text-recognition-korean:16.0.0")

    testImplementation("junit:junit:4.13.2")
    // 단위 테스트에서도 org.json 을 그대로 쓴다 (v1.5.5 — 업데이트 릴리즈 파싱 점검)
    testImplementation("org.json:json:20240303")
}
