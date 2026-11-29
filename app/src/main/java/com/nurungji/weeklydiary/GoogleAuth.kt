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
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.ServerSocket
import java.net.URL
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

    private val prefs: SharedPreferences =
        activity.getSharedPreferences("nurungji_google", Context.MODE_PRIVATE)

    fun isConnected(clientId: String): Boolean =
        clientId.isNotEmpty() && prefs.contains("at_$clientId")

    fun disconnect(clientId: String) {
        prefs.edit()
            .remove("at_$clientId")
            .remove("rt_$clientId")
            .remove("exp_$clientId")
            .remove("sec_$clientId")
            .apply()
    }

    /** 유효한 액세스 토큰을 돌려준다. 만료됐으면 리프레시 토큰으로 갱신한다. */
    fun accessToken(clientId: String): String? {
        if (clientId.isEmpty()) return null
        val token = prefs.getString("at_$clientId", null) ?: return null
        val expiresAt = prefs.getLong("exp_$clientId", 0L)
        if (System.currentTimeMillis() < expiresAt - 60_000L) return token

        val refresh = prefs.getString("rt_$clientId", null) ?: return token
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
            json.optString("access_token").ifEmpty { token }
        } catch (t: Throwable) {
            token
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
                    "prompt" to "consent",
                    "include_granted_scopes" to "true",
                    "state" to state
                ).joinToString("&") { (k, v) -> "$k=${URLEncoder.encode(v, "UTF-8")}" }
                val authUrl = "https://accounts.google.com/o/oauth2/v2/auth?$query"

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
                val json = postForm("https://oauth2.googleapis.com/token", params)
                saveTokens(clientId, clientSecret, json, null)
                onDone(true, "")
            } catch (t: Throwable) {
                onDone(false, t.message ?: "연결에 실패했습니다")
            } finally {
                try {
                    server?.close()
                } catch (e: Throwable) {
                    // 무시
                }
            }
        }.start()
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
                <p style="margin:0;font-size:13px;color:#6B6153">누룽지 다이어리 앱으로 돌아가 주세요.</p>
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
