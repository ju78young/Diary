package com.nurungji.weeklydiary

import android.os.Handler
import android.os.Looper
import android.util.Base64
import android.webkit.JavascriptInterface
import android.webkit.WebView
import android.widget.Toast
import org.json.JSONObject
import java.io.BufferedOutputStream
import java.io.File
import java.io.FileOutputStream
import java.io.RandomAccessFile
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors

/**
 * 웹 화면(window.NurungjiBridge)에서 부르는 네이티브 기능 모음.
 * 큰 파일(사진 포함 백업 JSON)은 청크로 나눠 주고받아 웹뷰 문자열 한계를 피한다.
 */
class WebAppBridge(
    private val activity: MainActivity,
    private val webView: WebView,
    private val account: GoogleAccount,
    private val ocr: OcrReader
) {

    private val main = Handler(Looper.getMainLooper())
    private val io = Executors.newFixedThreadPool(3)
    private val auth = GoogleAuth(activity)

    companion object {
        /** JS 가 "이 계정으로" 를 가리킬 때 쓰는 예약어 — 네이티브 구글 계정 슬롯 */
        const val NATIVE_KEY = "native"
    }

    private data class UploadJob(
        val clientId: String,
        val method: String,
        val url: String,
        val headers: Map<String, String>
    )

    private val uploadStreams = ConcurrentHashMap<String, BufferedOutputStream>()
    private val uploadJobs = ConcurrentHashMap<String, UploadJob>()
    private val saveStreams = ConcurrentHashMap<String, BufferedOutputStream>()
    private val saveFiles = ConcurrentHashMap<String, File>()
    private val saveNames = ConcurrentHashMap<String, String>()
    private val saveMimes = ConcurrentHashMap<String, String>()
    private val downloadFiles = ConcurrentHashMap<String, File>()
    private val ocrStreams = ConcurrentHashMap<String, BufferedOutputStream>()

    /* ---------------- 기본 ---------------- */

    @JavascriptInterface
    fun appVersion(): String = BuildConfig.VERSION_NAME      // build.gradle.kts 의 versionName 과 늘 같다

    @JavascriptInterface
    fun platform(): String = "android"

    /** 다음 사진 선택의 화질 모드 — "memo" 면 원본 해상도·화질 그대로 받는다 (v1.2.3) */
    @JavascriptInterface
    fun setPhotoPickMode(mode: String) {
        activity.setPhotoPickMode(mode)
    }

    @JavascriptInterface
    fun toast(message: String) {
        main.post { Toast.makeText(activity, message, Toast.LENGTH_SHORT).show() }
    }

    /** 현재 보고 있는 화면을 안드로이드 'PDF로 저장' 창으로 보낸다. */
    @JavascriptInterface
    fun saveAsPdf(title: String) {
        activity.printToPdf(title)
    }

    /** 1년 다이어리처럼 가로(A4 landscape)로 인쇄할 때. */
    @JavascriptInterface
    fun saveAsPdfLandscape(title: String) {
        activity.printToPdf(title, true)
    }

    /* ---------------- 구글 OAuth ---------------- */

    @JavascriptInterface
    fun googleConnect(id: String, clientId: String, clientSecret: String, scope: String) {
        if (clientId.isEmpty()) {
            finishOAuth(id, false, "클라이언트 ID가 없습니다")
            return
        }
        auth.connect(clientId, clientSecret, scope) { ok, message ->
            finishOAuth(id, ok, message, if (ok) auth.emailOf(clientId) else "")
        }
    }

    @JavascriptInterface
    fun googleConnected(clientId: String): Boolean =
        if (clientId == NATIVE_KEY) account.isConnected() else auth.isConnected(clientId)

    /** 마지막 구글 인증 오류 — 동기화 카드가 이유를 그대로 보여 준다 (v1.7.0) */
    @JavascriptInterface
    fun googleLastError(clientId: String): String =
        try { auth.lastError(clientId) } catch (t: Throwable) { "" }

    @JavascriptInterface
    fun googleDisconnect(clientId: String) {
        auth.disconnect(clientId)
    }

    fun finishOAuth(id: String, ok: Boolean, error: String, email: String = "") {
        val obj = JSONObject().put("id", id).put("ok", ok)
        if (email.isNotEmpty()) obj.put("email", email)
        if (!ok) obj.put("error", error)
        js("window.NurungjiOAuth && window.NurungjiOAuth.onResult(${JSONObject.quote(obj.toString())});")
    }

    /* ---------------- 구글 계정 원터치 연결 (Android 네이티브 OAuth) ---------------- */

    /** 연결 상태·이메일·만료 시각·허용 권한 — 동기 호출(저장된 값만 읽는다) */
    @JavascriptInterface
    fun googleState(): String = account.stateJson().toString()

    /** 폰에 로그인된 구글 계정을 골라 권한을 승인받는다. scopesCsv 는 공백/쉼표로 구분. */
    @JavascriptInterface
    fun googleSignIn(id: String, scopesCsv: String) {
        val scopes = scopesCsv.split(' ', ',', ';')
            .map { it.trim() }
            .filter { it.isNotEmpty() }
        main.post { account.signIn(scopes) { obj -> finishNativeOAuth(id, obj) } }
    }

    /** 만료된 토큰을 조용히 다시 받아 온다. */
    @JavascriptInterface
    fun googleToken(id: String) {
        main.post {
            account.refresh { obj ->
                js("window.NurungjiOAuth && window.NurungjiOAuth.onToken(${quote(id)}, ${quote(obj.toString())});")
            }
        }
    }

    @JavascriptInterface
    fun googleSignOut() {
        account.disconnect()
    }

    private fun finishNativeOAuth(id: String, obj: JSONObject) {
        val out = JSONObject(obj.toString()).put("id", id)
        js("window.NurungjiOAuth && window.NurungjiOAuth.onResult(${quote(out.toString())});")
    }

    /* ---------------- 한국어 OCR (계좌 캡처 금액 읽기) ---------------- */

    @JavascriptInterface
    fun ocrBegin(id: String): Boolean {
        return try {
            val file = File(activity.cacheDir, "ocr_$id.jpg")
            ocrStreams[id] = BufferedOutputStream(FileOutputStream(file))
            true
        } catch (t: Throwable) {
            false
        }
    }

    @JavascriptInterface
    fun ocrChunk(id: String, base64Chunk: String): Boolean {
        val out = ocrStreams[id] ?: return false
        return try {
            out.write(Base64.decode(base64Chunk, Base64.DEFAULT))
            true
        } catch (t: Throwable) {
            false
        }
    }

    /** 받은 이미지를 ML Kit 한국어 OCR 로 읽고, 금액 후보를 JS 로 돌려준다. */
    @JavascriptInterface
    fun ocrEnd(id: String) {
        try {
            ocrStreams.remove(id)?.let { out ->
                out.flush()
                out.close()
            }
        } catch (t: Throwable) {
            // 이미 닫힘
        }
        val file = File(activity.cacheDir, "ocr_$id.jpg")
        if (!file.exists() || file.length() == 0L) {
            file.delete()
            val err = JSONObject().put("ok", false).put("error", "이미지를 받지 못했습니다").toString()
            js("window.NurungjiOcr && window.NurungjiOcr.onResult(${quote(id)}, ${quote(err)});")
            return
        }
        io.execute {
            ocr.recognize(file) { obj ->
                js("window.NurungjiOcr && window.NurungjiOcr.onResult(${quote(id)}, ${quote(obj.toString())});")
                file.delete()
            }
        }
    }

    @JavascriptInterface
    fun ocrCancel(id: String) {
        try {
            ocrStreams.remove(id)?.close()
        } catch (t: Throwable) {
            // 무시
        }
        File(activity.cacheDir, "ocr_$id.jpg").delete()
    }

    /* ---------------- HTTP ---------------- */

    @JavascriptInterface
    fun http(id: String, clientId: String, method: String, url: String, headersJson: String, body: String) {
        io.execute {
            try {
                val (status, text) = send(clientId, method, url, parseHeaders(headersJson), body.ifEmpty { null }, null)
                js("window.NurungjiNet && window.NurungjiNet.onResult(${quote(id)}, $status, ${quote(text)});")
            } catch (t: Throwable) {
                js("window.NurungjiNet && window.NurungjiNet.onResult(${quote(id)}, -1, ${quote(t.message ?: "네트워크 오류")});")
            }
        }
    }

    /* ---------------- 청크 업로드 (드라이브 백업) ---------------- */

    @JavascriptInterface
    fun uploadBegin(id: String, clientId: String, method: String, url: String, headersJson: String) {
        try {
            val file = File(activity.cacheDir, "up_$id.bin")
            uploadStreams[id] = BufferedOutputStream(FileOutputStream(file))
            uploadJobs[id] = UploadJob(clientId, method, url, parseHeaders(headersJson))
        } catch (t: Throwable) {
            js("window.NurungjiNet && window.NurungjiNet.onResult(${quote(id)}, -1, ${quote("업로드 준비 실패")});")
        }
    }

    @JavascriptInterface
    fun uploadChunk(id: String, base64Chunk: String): Boolean {
        val out = uploadStreams[id] ?: return false
        return try {
            out.write(Base64.decode(base64Chunk, Base64.DEFAULT))
            true
        } catch (t: Throwable) {
            false
        }
    }

    @JavascriptInterface
    fun uploadEnd(id: String) {
        val job = uploadJobs.remove(id)
        val out = uploadStreams.remove(id)
        io.execute {
            val file = File(activity.cacheDir, "up_$id.bin")
            try {
                try {
                    out?.flush()
                    out?.close()
                } catch (t: Throwable) {
                    // 이미 닫힘
                }
                if (job == null) throw IllegalStateException("업로드 작업이 없습니다")
                val (status, text) = send(job.clientId, job.method, job.url, job.headers, null, file)
                js("window.NurungjiNet && window.NurungjiNet.onResult(${quote(id)}, $status, ${quote(text)});")
            } catch (t: Throwable) {
                js("window.NurungjiNet && window.NurungjiNet.onResult(${quote(id)}, -1, ${quote(t.message ?: "업로드 실패")});")
            } finally {
                file.delete()
            }
        }
    }

    /* ---------------- 청크 다운로드 (드라이브 복원) ---------------- */

    @JavascriptInterface
    fun download(id: String, clientId: String, url: String, headersJson: String) {
        io.execute {
            val file = File(activity.cacheDir, "dl_$id.bin")
            try {
                val (status, _) = send(clientId, "GET", url, parseHeaders(headersJson), null, null, file)
                if (status in 200..299) {
                    downloadFiles[id] = file
                    js("window.NurungjiNet && window.NurungjiNet.onDownloaded(${quote(id)}, $status, ${file.length()});")
                } else {
                    js("window.NurungjiNet && window.NurungjiNet.onDownloaded(${quote(id)}, -1, 0);")
                }
            } catch (t: Throwable) {
                js("window.NurungjiNet && window.NurungjiNet.onDownloaded(${quote(id)}, -1, 0);")
            }
        }
    }

    @JavascriptInterface
    fun cacheRead(id: String, offset: Long, maxBytes: Int): String {
        val file = downloadFiles[id] ?: File(activity.cacheDir, "dl_$id.bin")
        if (!file.exists()) return ""
        return try {
            RandomAccessFile(file, "r").use { raf ->
                val size = raf.length()
                if (offset >= size) return ""
                val length = minOf(maxBytes.toLong(), size - offset).toInt()
                raf.seek(offset)
                val buf = ByteArray(length)
                raf.readFully(buf)
                Base64.encodeToString(buf, Base64.NO_WRAP)
            }
        } catch (t: Throwable) {
            ""
        }
    }

    @JavascriptInterface
    fun cacheSize(id: String): Long {
        val file = downloadFiles[id] ?: File(activity.cacheDir, "dl_$id.bin")
        return if (file.exists()) file.length() else 0L
    }

    @JavascriptInterface
    fun cacheClear(id: String) {
        downloadFiles.remove(id)?.delete()
        File(activity.cacheDir, "dl_$id.bin").delete()
    }

    /* ---------------- 파일 저장 (SAF) ---------------- */

    @JavascriptInterface
    fun saveBegin(id: String, name: String, mime: String) {
        try {
            val file = File(activity.cacheDir, "sv_$id.bin")
            saveFiles[id] = file
            saveNames[id] = name
            saveMimes[id] = mime
            saveStreams[id] = BufferedOutputStream(FileOutputStream(file))
        } catch (t: Throwable) {
            onSaveDone(id, false, "파일을 준비할 수 없습니다")
        }
    }

    @JavascriptInterface
    fun saveChunk(id: String, base64Chunk: String): Boolean {
        val out = saveStreams[id] ?: return false
        return try {
            out.write(Base64.decode(base64Chunk, Base64.DEFAULT))
            true
        } catch (t: Throwable) {
            false
        }
    }

    @JavascriptInterface
    fun saveEnd(id: String) {
        try {
            saveStreams.remove(id)?.let { out ->
                out.flush()
                out.close()
            }
        } catch (t: Throwable) {
            // 무시
        }
        val file = saveFiles.remove(id)
        if (file == null || !file.exists()) {
            onSaveDone(id, false, "저장할 내용이 없습니다")
            return
        }
        val name = saveNames.remove(id) ?: "누룽지_백업.json"
        val mime = saveMimes.remove(id) ?: "application/json"
        activity.launchCreateDocument(id, name, mime, file)
    }

    fun onSaveDone(id: String, ok: Boolean, detail: String) {
        js("window.NurungjiFile && window.NurungjiFile.onSave(${quote(id)}, $ok, ${quote(detail)});")
    }

    /* ---------------- 파일 열기 (SAF) ---------------- */

    @JavascriptInterface
    fun pickFile(id: String, mime: String) {
        activity.launchOpenDocument(id, mime)
    }

    fun onPickDone(id: String, ok: Boolean, name: String, size: Long) {
        js("window.NurungjiFile && window.NurungjiFile.onPick(${quote(id)}, $ok, ${quote(name)}, $size);")
    }

    @JavascriptInterface
    fun pickCacheRead(id: String, offset: Long, maxBytes: Int): String {
        val file = File(activity.cacheDir, "pk_$id.bin")
        if (!file.exists()) return ""
        return try {
            RandomAccessFile(file, "r").use { raf ->
                val size = raf.length()
                if (offset >= size) return ""
                val length = minOf(maxBytes.toLong(), size - offset).toInt()
                raf.seek(offset)
                val buf = ByteArray(length)
                raf.readFully(buf)
                Base64.encodeToString(buf, Base64.NO_WRAP)
            }
        } catch (t: Throwable) {
            ""
        }
    }

    @JavascriptInterface
    fun pickCacheSize(id: String): Long {
        val file = File(activity.cacheDir, "pk_$id.bin")
        return if (file.exists()) file.length() else 0L
    }

    @JavascriptInterface
    fun pickCacheClear(id: String) {
        File(activity.cacheDir, "pk_$id.bin").delete()
    }

    /* ---------------- 앱 업데이트 (v1.5.5) ---------------- */

    private val updateFiles = ConcurrentHashMap<String, File>()

    /** GitHub 최신 릴리즈를 읽어 화면에 알린다 — window.NurungjiUpdate.onCheck(id, json) */
    @JavascriptInterface
    fun updateCheck(id: String) {
        io.execute {
            val json = try {
                UpdateChecker.fetchLatest(BuildConfig.VERSION_NAME).toString()
            } catch (t: Throwable) {
                JSONObject().put("ok", false).put("current", BuildConfig.VERSION_NAME)
                    .put("error", t.message ?: "업데이트를 확인하지 못했습니다").toString()
            }
            js("window.NurungjiUpdate && window.NurungjiUpdate.onCheck(${quote(id)}, ${quote(json)});")
        }
    }

    /** APK 를 받아 확인한 뒤 시스템 설치 화면을 연다 — onProgress · onReady · onInstall */
    @JavascriptInterface
    fun updateDownload(id: String, url: String, name: String, size: Long, sha256: String) {
        io.execute {
            val safe = name.replace(Regex("[^A-Za-z0-9._-]"), "_").ifEmpty { "update.apk" }
            // v1.6.0 — cacheDir 는 설치 화면이 떠 있는 사이 시스템이 지울 수 있다.
            //   받은 파일은 앱 전용 폴더(filesDir)에 둬서 설치가 중간에 깨지지 않게 한다.
            val file = File(File(activity.filesDir, "update"), safe)
            var last = 0L
            val (ok, why) = UpdateChecker.download(url, file, size, sha256) { got, total ->
                val now = System.currentTimeMillis()
                if (now - last >= 180 || (total > 0 && got >= total)) {
                    last = now
                    js("window.NurungjiUpdate && window.NurungjiUpdate.onProgress(${quote(id)}, $got, $total);")
                }
            }
            if (ok) {
                updateFiles[id] = file
                js("window.NurungjiUpdate && window.NurungjiUpdate.onReady(${quote(id)}, true, ${quote(why)});")
                activity.openUpdateInstaller(id, file)
            } else {
                js("window.NurungjiUpdate && window.NurungjiUpdate.onReady(${quote(id)}, false, ${quote(why)});")
            }
        }
    }

    /** 이미 받아 둔 APK 의 설치 화면을 다시 연다 (권한을 허용하고 돌아왔을 때) */
    @JavascriptInterface
    fun updateInstall(id: String) {
        val file = updateFiles[id]
        if (file == null || !file.isFile) {
            js("window.NurungjiUpdate && window.NurungjiUpdate.onInstall(${quote(id)}, false, ${quote("내려받은 파일이 없습니다")});")
            return
        }
        activity.openUpdateInstaller(id, file)
    }

    fun onInstallResult(id: String, ok: Boolean, message: String) {
        js("window.NurungjiUpdate && window.NurungjiUpdate.onInstall(${quote(id)}, $ok, ${quote(message)});")
    }

    /* ---------------- 내부 도우미 ---------------- */

    private fun quote(value: String): String = JSONObject.quote(value)

    private fun js(code: String) {
        main.post {
            try {
                webView.evaluateJavascript(code, null)
            } catch (t: Throwable) {
                // 웹뷰가 이미 닫힘
            }
        }
    }

    private fun parseHeaders(json: String): Map<String, String> {
        if (json.isBlank()) return emptyMap()
        return try {
            val obj = JSONObject(json)
            val map = mutableMapOf<String, String>()
            val keys = obj.keys()
            while (keys.hasNext()) {
                val k = keys.next()
                map[k] = obj.optString(k, "")
            }
            map
        } catch (t: Throwable) {
            emptyMap()
        }
    }

    /** 응답 (status, bodyText). saveTo 가 있으면 본문을 파일로 저장한다. */
    private fun send(
        clientId: String,
        method: String,
        url: String,
        headers: Map<String, String>,
        body: String?,
        uploadFile: File?,
        saveTo: File? = null
    ): Pair<Int, String> {
        val conn = URL(url).openConnection() as HttpURLConnection
        conn.requestMethod = method
        conn.connectTimeout = 30_000
        conn.readTimeout = 120_000
        conn.instanceFollowRedirects = true
        try {
            headers.forEach { (k, v) -> if (v.isNotEmpty()) conn.setRequestProperty(k, v) }
            if (clientId.isNotEmpty()) {
                val token = if (clientId == NATIVE_KEY) account.tokenOrNull() else auth.accessToken(clientId)
                token?.let { conn.setRequestProperty("Authorization", "Bearer $it") }
            }
            if (uploadFile != null) {
                conn.setFixedLengthStreamingMode(uploadFile.length())
                conn.doOutput = true
                conn.outputStream.use { out ->
                    uploadFile.inputStream().use { input -> input.copyTo(out, 64 * 1024) }
                }
            } else if (body != null) {
                val bytes = body.toByteArray(Charsets.UTF_8)
                conn.setFixedLengthStreamingMode(bytes.size)
                conn.doOutput = true
                conn.outputStream.use { it.write(bytes) }
            }

            val status = conn.responseCode
            if (saveTo != null && status in 200..299) {
                conn.inputStream.use { input ->
                    saveTo.outputStream().use { out -> input.copyTo(out, 64 * 1024) }
                }
                return status to ""
            }
            val stream = if (status in 200..299) conn.inputStream else conn.errorStream
            val text = stream?.bufferedReader()?.use { it.readText() } ?: ""
            return status to text
        } finally {
            conn.disconnect()
        }
    }
}
