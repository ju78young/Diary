package com.nurungji.weeklydiary

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import android.net.Uri
import androidx.browser.customtabs.CustomTabsIntent
import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.net.ConnectException
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.ServerSocket
import java.net.SocketException
import java.net.SocketTimeoutException
import java.net.URL
import java.net.UnknownHostException
import java.net.URLDecoder
import java.net.URLEncoder
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Base64

/**
 * 구글 OAuth(PKCE) — 인증은 Custom Tabs(실제 브라우저)에서 받고,
 * 리디렉션은 앱 안의 127.0.0.1 루프백 서버가 받는다.
 * → WebView 안에서 구글 로그인을 하지 않으므로 'disallowed_useragent' 차단을 피한다.
 *
 * Google Cloud Console 에서 OAuth 클라이언트 ID 유형을 "데스크톱 앱"으로 만들면
 * 리디렉션 URI(http://127.0.0.1:포트)를 따로 등록하지 않아도 된다.
 */
class GoogleAuth(private val activity: Activity) {

    companion object {
        /**
         * 앱 화면이 앞에 떠 있는지 — MainActivity 의 onResume/onPause 가 알려 준다.
         *
         * 구글 인증은 Chrome Custom Tab(실제 브라우저)에서 받는다. 승인이 끝나면 구글은
         * 127.0.0.1 로 돌려보내는데, 그 순간 앱은 Custom Tab 뒤(백그라운드)에 있다.
         * 안드로이드 14+ / 삼성 One UI 는 백그라운드 앱의 DNS·네트워크를 막아서
         * 토큰 교환(postForm)이 `Unable to resolve host "oauth2.googleapis.com"` 로 실패했다.
         * 그래서 토큰 교환은 '앱이 다시 앞으로 나온 뒤'에 하고, 그래도 잠깐 막히면 몇 번 더 시도한다.
         */
        /** 사용자가 Custom Tab 을 닫고 돌아오기를 기다리는 최대 시간(2분 30초) */
        private const val FOREGROUND_WAIT_MS = 150_000L

        @Volatile
        private var foreground: Boolean = true

        fun onAppForeground() {
            foreground = true
        }

        fun onAppBackground() {
            foreground = false
        }

        fun isAppForeground(): Boolean = foreground
    }

    private val prefs: SharedPreferences =
        activity.getSharedPreferences("nurungji_google", Context.MODE_PRIVATE)

    fun isConnected(clientId: String): Boolean {
        if (clientId.isEmpty()) return false
        if (!prefs.contains("at_$clientId")) return false
        /* v1.7.0 — 리프레시 토큰 없이 이미 만료된 액세스 토큰만 남아 있으면
           '연결됨'으로 보지 않는다. (예전에는 이 상태에서 sync 가 401 을 받고
           '연결 만료'와 '연결됨'을 오가며 헷갈리게 만들었다) */
        val refresh = prefs.getString("rt_$clientId", "") ?: ""
        val exp = prefs.getLong("exp_$clientId", 0L)
        return refresh.isNotEmpty() || System.currentTimeMillis() < exp - 60_000L
    }

    /** 마지막으로 겪은 구글 인증 오류 — 화면(동기화 카드)이 그대로 보여 준다 (v1.7.0) */
    fun lastError(clientId: String): String =
        if (clientId.isEmpty()) "" else (prefs.getString("err_$clientId", "") ?: "")

    private fun setLastError(clientId: String, msg: String) {
        prefs.edit().putString("err_$clientId", msg.take(220)).apply()
    }

    private fun clearLastError(clientId: String) {
        prefs.edit().remove("err_$clientId").apply()
    }

    fun disconnect(clientId: String) {
        prefs.edit()
            .remove("at_$clientId")
            .remove("rt_$clientId")
            .remove("exp_$clientId")
            .remove("sec_$clientId")
            .remove("err_$clientId")
            .apply()
    }

    /** 연결된 계정 이메일 (없으면 빈 문자열) — 동기화 카드에 누구 계정인지 보여 준다 (v1.5.9) */
    fun emailOf(clientId: String): String {
        if (clientId.isEmpty()) return ""
        return prefs.getString("em_$clientId", "") ?: ""
    }

    /** 유효한 액세스 토큰을 돌려준다. 만료됐으면 리프레시 토큰으로 갱신한다. */
    fun accessToken(clientId: String): String? {
        if (clientId.isEmpty()) return null
        val token = prefs.getString("at_$clientId", null) ?: return null
        val expiresAt = prefs.getLong("exp_$clientId", 0L)
        if (System.currentTimeMillis() < expiresAt - 60_000L) return token

        val refresh = prefs.getString("rt_$clientId", null)
        if (refresh.isNullOrEmpty()) {
            // 액세스 토큰만 있고 리프레시 토큰이 없으면 갱신할 길이 없다 — 죽은 토큰으로 실패를 반복하지 않게 지운다
            setLastError(clientId, "구글 연결이 만료되었습니다 — 다시 연결해 주세요")
            clearTokens(clientId)
            return null
        }
        val secret = prefs.getString("sec_$clientId", "") ?: ""
        return try {
            val params = mutableMapOf(
                "client_id" to clientId,
                "refresh_token" to refresh,
                "grant_type" to "refresh_token"
            )
            if (secret.isNotEmpty()) params["client_secret"] = secret
            val json = postForm("https://oauth2.googleapis.com/token", params)
            saveTokens(clientId, secret, json, refresh)
            json.optString("access_token").ifEmpty { null }
        } catch (t: Throwable) {
            /* v1.5.9 — 예전에는 만료된 예전 토큰을 그대로 돌려줘서 요청이 401 로 실패하고,
               화면에는 이유 없는 “동기화 실패”만 20초마다 반복됐다.
               리프레시가 거부(invalid_grant)되면 토큰을 지우고 null 을 돌려줘
               “다시 연결”로 넘어가게 한다. */
            val msg = t.message ?: ""
            if (msg.contains("invalid_grant", true) || msg.contains("invalid_client", true) ||
                msg.contains("unauthorized_client", true) || msg.contains("expired", true)
            ) {
                /* v1.7.0 — 왜 끊겼는지 그대로 남긴다. invalid_client 면 클라이언트 ID·보안 비밀
                   짝이 맞지 않는다는 뜻이라, 다시 연결해도 같은 곳에서 또 막힌다. */
                val why = if (msg.contains("invalid_client", true))
                    "구글 클라이언트 설정이 맞지 않습니다 (invalid_client) — 고급 설정의 클라이언트 ID·보안 비밀을 확인하고 다시 연결해 주세요"
                else "구글 연결이 만료되었습니다 (7일) — 다시 연결해 주세요"
                setLastError(clientId, why)
                clearTokens(clientId)
                null
            } else {
                // 잠긴 네트워크 — 토큰은 남겨 두고 다음에 다시 시도한다
                token
            }
        }
    }

    private fun clearTokens(clientId: String) {
        prefs.edit()
            .remove("at_$clientId")
            .remove("rt_$clientId")
            .remove("exp_$clientId")
            .apply()
    }

    /** 토큰으로 계정 이메일을 한 번 읽어 온다 (동기화 카드에 누구 계정인지 표시) — v1.5.9 */
    private fun fetchEmail(token: String): String? {
        return try {
            val conn = URL("https://www.googleapis.com/oauth2/v3/userinfo").openConnection() as HttpURLConnection
            conn.requestMethod = "GET"
            conn.connectTimeout = 8_000
            conn.readTimeout = 8_000
            conn.setRequestProperty("Authorization", "Bearer $token")
            val code = conn.responseCode
            val text = (if (code in 200..299) conn.inputStream else conn.errorStream)
                ?.bufferedReader()?.use { it.readText() } ?: ""
            conn.disconnect()
            if (code !in 200..299) return null
            JSONObject(text).optString("email", "").ifEmpty { null }
        } catch (t: Throwable) {
            null
        }
    }

    /**
     * 인증 플로우를 백그라운드에서 진행한다. onDone(성공여부, 오류메시지) 는 작업 스레드에서 불린다.
     */
    fun connect(
        clientId: String,
        clientSecret: String,
        scope: String,
        onDone: (Boolean, String) -> Unit
    ) {
        Thread {
            var server: ServerSocket? = null
            try {
                val verifier = randomUrlSafe(48)
                val challenge = sha256Base64Url(verifier)
                val state = randomUrlSafe(12)

                server = ServerSocket(0, 1, InetAddress.getByName("127.0.0.1"))
                val port = server.localPort
                val redirect = "http://127.0.0.1:$port/oauth2redirect"

                val query = listOf(
                    "client_id" to clientId,
                    "redirect_uri" to redirect,
                    "response_type" to "code",
                    "scope" to scope,
                    "code_challenge" to challenge,
                    "code_challenge_method" to "S256",
                    "access_type" to "offline",
                    /* v1.5.9 — prompt=consent 를 뺐다.
                       예전에는 연결할 때마다 동의 화면이 강제로 떠서 “왜 자꾸 로그인을 해줘야 하나”
                       하는 상황이됐다. 이제 한 번만 동의하면 같은 계정에서는 화면 없이 바로 토큰을 받는다.
                       (다른 계정으로 바꿀 때는 select_account 가 계정 고르기만 띄운다) */
                    "prompt" to "select_account",
                    // include_granted_scopes 는 넣지 않는다 (v1.5.6b) — 같은 OAuth 클라이언트로
                    // 이미 승인된 youtube.upload 까지 함께 요청되어 구글이 400 invalid_request 로 막는다.
                    "state" to state
                ).toMutableList()
                // 이전에 연결했던 계정이 있으면 그 계정을 미리 골라 둔다 (계정 고르기 화면도 건너뛴다)
                val known = emailOf(clientId)
                if (known.isNotEmpty()) query.add("login_hint" to known)
                val authUrl = "https://accounts.google.com/o/oauth2/v2/auth?" +
                    query.joinToString("&") { (k, v) -> "$k=${URLEncoder.encode(v, "UTF-8")}" }

                activity.runOnUiThread { openCustomTab(authUrl) }

                server.soTimeout = 170_000
                val socket = server.accept()
                val code: String = socket.use { s ->
                    val reader = BufferedReader(InputStreamReader(s.getInputStream(), "UTF-8"))
                    val requestLine = reader.readLine() ?: ""
                    val target = requestLine.split(" ").getOrNull(1) ?: ""
                    val params = parseQuery(target)
                    val failed = params["error"] != null
                    val html = buildResultPage(if (failed) "연결이 취소되었습니다" else "연결되었습니다", failed)
                    val out = s.getOutputStream()
                    val bytes = html.toByteArray(Charsets.UTF_8)
                    out.write("HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: ${bytes.size}\r\nConnection: close\r\n\r\n".toByteArray(Charsets.UTF_8))
                    out.write(bytes)
                    out.flush()

                    if (params["state"] != state) throw IllegalStateException("보안 확인(state) 불일치")
                    params["code"] ?: throw IllegalStateException(params["error"] ?: "승인 코드를 받지 못했습니다")
                }

                val params = mutableMapOf(
                    "client_id" to clientId,
                    "code" to code,
                    "code_verifier" to verifier,
                    "grant_type" to "authorization_code",
                    "redirect_uri" to redirect
                )
                if (clientSecret.isNotEmpty()) params["client_secret"] = clientSecret

                // 사용자가 Custom Tab 을 닫고 앱으로 돌아올 때까지 기다린다(최대 2분 30초).
                // 돌아온 뒤에 토큰을 받아야 DNS 차단을 피할 수 있다.
                awaitForeground(FOREGROUND_WAIT_MS)
                val json = postFormWithRetry("https://oauth2.googleapis.com/token", params)
                saveTokens(clientId, clientSecret, json, null)
                // 계정 이메일도 함께 남긴다 — 동기화 카드에 누구 계정인지 보이고,
                //   다시 연결할 때 login_hint 로 계정 고르기를 건너뛴다 (v1.5.9)
                clearLastError(clientId)
                try {
                    val token = prefs.getString("at_$clientId", "") ?: ""
                    val mail = if (token.isNotEmpty()) fetchEmail(token) else null
                    if (mail != null && mail.isNotEmpty()) prefs.edit().putString("em_$clientId", mail).apply()
                } catch (t: Throwable) { /* 이메일을 못 읽어도 연결은 된 것 */ }
                onDone(true, "")
            } catch (t: Throwable) {
                onDone(false, friendlyError(t))
            } finally {
                try {
                    server?.close()
                } catch (e: Throwable) {
                    // 무시
                }
            }
        }.start()
    }

    /** 앱이 다시 앞으로 나올 때까지 기다린다. 이미 앞에 있으면 곧바로 지나간다. */
    private fun awaitForeground(limitMs: Long) {
        val until = System.currentTimeMillis() + limitMs
        while (!isAppForeground() && System.currentTimeMillis() < until) {
            Thread.sleep(200)
        }
    }

    /**
     * 토큰 교환 — 앱으로 돌아오는 순간에도 DNS 가 잠깐 막혀 UnknownHostException 이 날 수 있다.
     * 일시적인 네트워크 오류면 800ms 간격으로 25번(약 20초) 다시 시도한다.
     * (같은 승인 코드로 다시 보내는 것이라 코드가 아직 살아 있는 동안은 그대로 통한다.)
     */
    private fun postFormWithRetry(
        url: String,
        params: Map<String, String>,
        tries: Int = 25
    ): JSONObject {
        var last: Throwable? = null
        for (i in 1..tries) {
            try {
                return postForm(url, params)
            } catch (t: Throwable) {
                last = t
                if (i == tries || !isRetryable(t)) throw t
                Thread.sleep(800)
            }
        }
        throw last ?: IllegalStateException("토큰을 받지 못했습니다")
    }

    /** 다시 보내 볼 만한 오류인지 — 잠깐 막힌 네트워크 오류나 구글 쪽 5xx·429 */
    private fun isRetryable(t: Throwable): Boolean =
        isTransientNetworkError(t) ||
            Regex("HTTP (5\\d\\d|429)").containsMatchIn(t.message ?: "")

    /** 잠깐 막혔다가 풀릴 수 있는 오류(호스트를 못 찾음 · 연결 거부 · 시간 초과 등)인지 */
    private fun isTransientNetworkError(t: Throwable): Boolean {
        var c: Throwable? = t
        while (c != null) {
            if (c is UnknownHostException || c is ConnectException ||
                c is SocketTimeoutException || c is SocketException
            ) return true
            c = c.cause
        }
        val m = t.message ?: ""
        return m.contains("Unable to resolve host", true) ||
            m.contains("Network is unreachable", true) ||
            m.contains("timeout", true)
    }

    private fun friendlyError(t: Throwable): String {
        val raw = (t.message ?: "").trim()
        // 승인 화면에서 너무 오래 머물러 루프백 서버가 기다리다 지친 경우
        if (t is SocketTimeoutException && raw.contains("accept", true)) {
            return "승인 시간이 지났습니다. 다시 연결해 주세요"
        }
        if (isTransientNetworkError(t)) {
            return "구글과 연결이 잠시 막혔습니다(네트워크). 와이파이·모바일 데이터를 확인하고 다시 연결해 주세요"
        }
        return raw.ifEmpty { "연결에 실패했습니다" }
    }

    private fun saveTokens(clientId: String, secret: String, json: JSONObject, keepRefresh: String?) {
        val access = json.optString("access_token")
        if (access.isEmpty()) {
            throw IllegalStateException(json.optString("error_description").ifEmpty { "토큰을 받지 못했습니다" })
        }
        val expiresIn = json.optLong("expires_in", 3600L)
        val refresh = json.optString("refresh_token").ifEmpty { keepRefresh ?: "" }
        prefs.edit()
            .putString("at_$clientId", access)
            .putLong("exp_$clientId", System.currentTimeMillis() + expiresIn * 1000L)
            .putString("rt_$clientId", refresh)
            .putString("sec_$clientId", secret)
            .apply()
    }

    fun postForm(url: String, params: Map<String, String>): JSONObject {
        val conn = URL(url).openConnection() as HttpURLConnection
        conn.requestMethod = "POST"
        conn.doOutput = true
        conn.connectTimeout = 30_000
        conn.readTimeout = 30_000
        conn.setRequestProperty("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8")
        val body = params.entries.joinToString("&") { (k, v) ->
            "${URLEncoder.encode(k, "UTF-8")}=${URLEncoder.encode(v, "UTF-8")}"
        }
        try {
            conn.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
            val code = conn.responseCode
            val text = (if (code in 200..299) conn.inputStream else conn.errorStream)
                ?.bufferedReader()?.use { it.readText() } ?: ""
            if (text.isBlank()) throw IllegalStateException("응답이 비어 있습니다 (HTTP $code)")
            /* v1.7.0 — 실패 응답도 그대로 돌려주면 호출한 쪽이 error_description 만 보고
               'invalid_client' 같은 진짜 이유를 놓친다. 실패는 코드와 함께 오류로 만든다. */
            if (code !in 200..299) {
                val j = try { JSONObject(text) } catch (e: Throwable) { null }
                val err = j?.optString("error", "") ?: ""
                val desc = j?.optString("error_description", "") ?: ""
                throw IllegalStateException(("HTTP $code $err $desc").trim())
            }
            return JSONObject(text)
        } finally {
            conn.disconnect()
        }
    }

    private fun openCustomTab(url: String) {
        try {
            val intent = CustomTabsIntent.Builder()
                .setShowTitle(true)
                .setUrlBarHidingEnabled(true)
                .build()
            intent.launchUrl(activity, Uri.parse(url))
        } catch (t: Throwable) {
            activity.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
        }
    }

    private fun buildResultPage(title: String, failed: Boolean): String {
        val color = if (failed) "#B4482F" else "#2F6B63"
        return """
            <!doctype html><html lang="ko"><head><meta charset="utf-8">
            <meta name="viewport" content="width=device-width,initial-scale=1">
            <title>$title</title></head>
            <body style="margin:0;font-family:-apple-system,'Noto Sans KR',sans-serif;background:#FBF6EC;color:#2F2A23;display:flex;align-items:center;justify-content:center;height:100vh;text-align:center">
              <div style="padding:28px 22px;border-radius:18px;background:#FFFDF8;border:1px solid #E4D9C4;box-shadow:0 12px 30px -18px rgba(60,45,25,.5);max-width:320px">
                <div style="font-size:34px;margin-bottom:6px">${if (failed) "😕" else "🌿"}</div>
                <h2 style="margin:6px 0 8px;font-size:18px;color:$color">$title</h2>
                <p style="margin:0;font-size:13px;color:#6B6153;line-height:1.55">
                  이 창이 저절로 닫히지 않으면<br><b>위쪽 X</b> 를 눌러 주세요.<br>
                  다이어리로 돌아오면 자동으로 마무리됩니다.
                </p>
              </div>
            </body></html>
        """.trimIndent()
    }

    private fun parseQuery(target: String): Map<String, String> {
        val q = target.substringAfter('?', "")
        if (q.isEmpty()) return emptyMap()
        val map = mutableMapOf<String, String>()
        for (part in q.split("&")) {
            if (part.isEmpty()) continue
            val k = part.substringBefore('=').let { URLDecoder.decode(it, "UTF-8") }
            val v = part.substringAfter('=', "").let { URLDecoder.decode(it, "UTF-8") }
            map[k] = v
        }
        return map
    }

    private fun randomUrlSafe(bytes: Int): String {
        val buf = ByteArray(bytes)
        SecureRandom().nextBytes(buf)
        return Base64.getUrlEncoder().withoutPadding().encodeToString(buf)
    }

    private fun sha256Base64Url(value: String): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(value.toByteArray(Charsets.US_ASCII))
        return Base64.getUrlEncoder().withoutPadding().encodeToString(digest)
    }
}
