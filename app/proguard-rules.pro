# 기본 ProGuard/R8 설정 (release 빌드용)
-keepclassmembers class com.nurungji.weeklydiary.WebAppBridge {
    public *;
}
-keep class com.nurungji.weeklydiary.** { *; }
