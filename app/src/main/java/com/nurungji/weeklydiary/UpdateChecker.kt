package com.nurungji.weeklydiary

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/**
 * 앱 안에서 새 버전을 확인하고 APK 를 내려받는다 (v1.5.5).
 *
 *  · GitHub `ju78young/Diary` 의 최신 릴리즈(releases/latest)만 본다.
 *  · 내려받은 APK 는 릴리즈에 적힌 크기·SHA-256 과 맞는지 확인한 뒤에만 설치 화면으로 넘긴다.
 *  · 덮어설치라 기록(IndexedDB)·사진·구글 동기화 설정이 그대로 남는다.
 *    (패키지 이름 com.nurungji.weeklydiary · 같은 디버그 서명 키로 빌드한다)
 */
object UpdateChecker {

    const val REPO = "ju78young/Diary"
    const val API_LATEST = "https://api.github.com/repos/$REPO/releases/latest"
    const val USER_AGENT = "NurungjiDiary-Android"

    /** 'v1.5.10' · '1.5' → [1, 5, 10] · [1, 5] */
    fun parseVersion(text: String?): List<Int> =
        Regex("\\d+").findAll(text ?: "").map { it.value.toIntOrNull() ?: 0 }.take(4).toList()

    /** latest 가 current 보다 새 버전인가 — 잘린 자리는 0 */
    fun isNewer(latest: String?, current: String?): Boolean {
        val a = parseVersion(latest).toMutableList()
        val b = parseVersion(current).toMutableList()
        if (a.isEmpty() || b.isEmpty()) return false
        val n = maxOf(a.size, b.size)
        while (a.size < n) a.add(0)
        while (b.size < n) b.add(0)
        for (i in 0 until n) {
            if (a[i] != b[i]) return a[i] > b[i]
        }
        return false
    }

    /** 릴리즈 자산 중 설치할 APK — 이름이 .apk 로 끝나는 첫 파일 */
    fun pickApk(assets: JSONArray?): JSONObject? {
        if (assets == null) return null
        for (i in 0 until assets.length()) {
            val a = assets.optJSONObject(i) ?: continue
            val name = a.optString("name")
            if (name.endsWith(".apk", ignoreCase = true) && a.optString("browser_download_url").isNotEmpty()) return a
        }
        return null
    }

    /** GitHub 응답 → 화면이 쓰는 모양 (digest 는 'sha256:…') */
    fun normalize(payload: JSONObject, current: String): JSONObject {
        val tag = payload.optString("tag_name").ifEmpty { payload.optString("name") }
        val version = parseVersion(tag).joinToString(".").ifEmpty { tag.removePrefix("v") }
        val apk = pickApk(payload.optJSONArray("assets"))
        val asset = JSONObject()
        if (apk != null) {
            val digest = apk.optString("digest")
            asset.put("name", apk.optString("name"))
            asset.put("url", apk.optString("browser_download_url"))
            asset.put("size", apk.optLong("size"))
            asset.put("sha256", if (digest.startsWith("sha256:", true)) digest.substring(7).lowercase() else "")
        }
        return JSONObject()
            .put("ok", true)
            .put("current", current)
            .put("latest", version)
            .put("tag", tag)
            .put("name", payload.optString("name").ifEmpty { tag })
            .put("notes", payload.optString("body"))
            .put("page", payload.optString("html_url"))
            .put("published", payload.optString("published_at"))
            .put("newer", isNewer(version, current))
            .put("asset", if (apk != null) asset else JSONObject.NULL)
    }

    /** 최신 릴리즈 읽기 — 실패하면 예외 */
    fun fetchLatest(current: String, apiUrl: String = API_LATEST, timeoutMs: Int = 10000): JSONObject {
        val conn = (URL(apiUrl).openConnection() as HttpURLConnection).apply {
            requestMethod = "GET"
            connectTimeout = timeoutMs
            readTimeout = timeoutMs
            setRequestProperty("User-Agent", "$USER_AGENT/$current")
            setRequestProperty("Accept", "application/vnd.github+json")
        }
        try {
            val code = conn.responseCode
            val text = (if (code in 200..299) conn.inputStream else conn.errorStream)
                ?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
            if (code !in 200..299) throw RuntimeException("GitHub 응답 $code")
            return normalize(JSONObject(text), current)
        } finally {
            conn.disconnect()
        }
    }

    fun sha256(file: File): String {
        val md = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buf = ByteArray(1 shl 20)
            while (true) {
                val n = input.read(buf)
                if (n <= 0) break
                md.update(buf, 0, n)
            }
        }
        return md.digest().joinToString("") { "%02x".format(it) }
    }

    /** 크기·SHA-256 확인 — 기록이 없으면 설치하지 않는다 */
    fun verify(file: File, expectedSize: Long, expectedSha: String): Pair<Boolean, String> {
        if (!file.isFile) return false to "내려받은 파일이 없습니다"
        if (expectedSize > 0 && file.length() != expectedSize) {
            return false to "크기가 다릅니다 (기록 ${expectedSize} / 받은 ${file.length()})"
        }
        if (expectedSha.isNotEmpty()) {
            val got = sha256(file)
            if (!got.equals(expectedSha, ignoreCase = true)) {
                return false to "SHA-256 이 다릅니다 (기록 ${expectedSha.take(12)}… / 받은 ${got.take(12)}…)"
            }
        } else if (expectedSize <= 0) {
            return false to "릴리즈에 크기·SHA-256 기록이 없어 확인할 수 없습니다"
        }
        return true to "크기·SHA-256 확인"
    }

    /** APK 내려받기 — .part 로 받고 끝나면 이름을 바꾼다. 진행률은 (받은, 전체) 바이트 */
    fun download(
        url: String,
        dest: File,
        expectedSize: Long,
        expectedSha: String,
        timeoutMs: Int = 30000,
        onProgress: (Long, Long) -> Unit = { _, _ -> }
    ): Pair<Boolean, String> {
        if (!url.startsWith("https://github.com/$REPO/releases/download/")) {
            return false to "이 저장소의 업데이트 파일 주소가 아닙니다"
        }
        dest.parentFile?.mkdirs()
        val part = File(dest.parentFile, dest.name + ".part")
        var got = 0L
        var total = expectedSize
        try {
            var current = URL(url)
            var conn: HttpURLConnection
            var hops = 0
            while (true) {
                conn = (current.openConnection() as HttpURLConnection).apply {
                    instanceFollowRedirects = true
                    requestMethod = "GET"
                    connectTimeout = timeoutMs
                    readTimeout = timeoutMs
                    setRequestProperty("User-Agent", USER_AGENT)
                    setRequestProperty("Accept", "*/*")
                }
                val code = conn.responseCode
                if (code in 300..399) {
                    val loc = conn.getHeaderField("Location") ?: break
                    conn.disconnect()
                    if (++hops > 6) return false to "내려받기 주소가 너무 여러 번 바뀝니다"
                    current = URL(current, loc)
                    continue
                }
                if (code !in 200..299) return false to "내려받기 실패 (HTTP $code)"
                break
            }
            if (conn.inputStream == null) return false to "내려받기 실패"
            if (conn.contentLengthLong > 0) total = conn.contentLengthLong
            FileOutputStream(part).use { out ->
                conn.inputStream.use { input ->
                    val buf = ByteArray(1 shl 16)
                    while (true) {
                        val n = input.read(buf)
                        if (n <= 0) break
                        out.write(buf, 0, n)
                        got += n
                        onProgress(got, total)
                    }
                }
            }
            conn.disconnect()
        } catch (t: Throwable) {
            part.delete()
            return false to "내려받지 못했습니다 (${t.message ?: t.javaClass.simpleName})"
        }
        if (expectedSize > 0 && got != expectedSize) {
            part.delete()
            return false to "내려받은 크기가 맞지 않습니다 ($got/$expectedSize)"
        }
        if (!part.renameTo(dest)) {
            part.delete()
            return false to "받은 파일을 정리하지 못했습니다"
        }
        return verify(dest, expectedSize, expectedSha)
    }
}
