package com.nurungji.weeklydiary

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.util.Log
import com.google.android.gms.auth.api.identity.AuthorizationRequest
import com.google.android.gms.auth.api.identity.AuthorizationResult
import com.google.android.gms.auth.api.identity.Identity
import com.google.android.gms.common.api.ApiException
import com.google.android.gms.common.api.Scope
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/**
 * 원터치 구글 계정 연결 — Android 네이티브 OAuth (Google Identity Services).
 *
 * WebView 안에서 구글 로그인을 하지 않는다(구글이 WebView OAuth 를 차단).
 * `Identity.getAuthorizationClient(activity).authorize()` 로 폰에 로그인된 계정을 고르고
 * 권한만 승인하면 액세스 토큰을 받는다. 동의 화면이 필요하면 PendingIntent 가 돌아오고,
 * MainActivity 가 그것을 띄운 뒤 결과를 [onResolutionResult] 로 넘겨 준다.
 *
 * 필요한 구글 콘솔 설정은 패키지 이름(com.nurungji.weeklydiary)과 서명 SHA-1 로 자동 매칭되므로
 * 클라이언트 ID 를 앱에 넣을 필요가 없다. (예전 PKCE 방식은 GoogleAuth.kt 에 그대로 남겨 두었다.)
 */
class GoogleAccount(private val activity: MainActivity) {

    companion object {
        const val SCOPE_CALENDAR = "https://www.googleapis.com/auth/calendar.readonly"
        const val SCOPE_DRIVE_FILE = "https://www.googleapis.com/auth/drive.file"
        const val SCOPE_DRIVE_READ = "https://www.googleapis.com/auth/drive.readonly"
        const val SCOPE_EMAIL = "https://www.googleapis.com/auth/userinfo.email"
        const val SCOPE_OPENID = "openid"

        /** 기본으로 요청하는 권한 — 캘린더 읽기 + 드라이브 백업/복원 + 계정 이메일 표시 */
        val DEFAULT_SCOPES = listOf(SCOPE_OPENID, SCOPE_EMAIL, SCOPE_CALENDAR, SCOPE_DRIVE_FILE)

        /** 백엔드가 만든 계좌 패치 파일까지 읽어야 할 때 추가로 요청하는 권한 */
        val READONLY_SCOPES = listOf(SCOPE_DRIVE_READ)

        private const val PREFS = "nurungji_google_account"
    }

    private val prefs = activity.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    /** 동의 화면이 떠 있는 동안 기다리는 콜백 (한 번에 하나) */
    private var pending: ((JSONObject) -> Unit)? = null

    /* ---------------- 상태 ---------------- */

    fun isConnected(): Boolean = !(prefs.getString("access", "") ?: "").isEmpty()

    fun scopes(): List<String> = try {
        val raw = prefs.getString("scopes", "") ?: ""
        if (raw.isEmpty()) emptyList() else {
            val arr = JSONArray(raw)
            (0 until arr.length()).map { arr.optString(it, "") }.filter { it.isNotEmpty() }
        }
    } catch (t: Throwable) {
        emptyList()
    }

    /** 지금 바로 쓸 수 있는 토큰(만료 1분 전까지). 없으면 null → JS 가 googleToken 으로 갱신을 요청한다. */
    fun tokenOrNull(): String? {
        val token = prefs.getString("access", "") ?: ""
        if (token.isEmpty()) return null
        val exp = prefs.getLong("exp", 0L)
        if (exp > 0L && System.currentTimeMillis() > exp - 60_000L) return null
        return token
    }

    fun stateJson(): JSONObject = JSONObject()
        .put("connected", isConnected())
        .put("email", prefs.getString("email", "") ?: "")
        .put("expiresAt", prefs.getLong("exp", 0L))
        .put("scopes", JSONArray(scopes()))

    /* ---------------- 연결 ---------------- */

    /**
     * 원터치 연결. 조용한 갱신에도 같은 함수를 쓴다(이미 동의한 계정이면 화면 없이 토큰만 받는다).
     */
    fun signIn(scopes: List<String>, done: (JSONObject) -> Unit) {
        val list = if (scopes.isEmpty()) DEFAULT_SCOPES else scopes
        pending = done
        val request = AuthorizationRequest.builder()
            .setRequestedScopes(list.map { Scope(it) })
            .build()
        try {
            Identity.getAuthorizationClient(activity).authorize(request)
                .addOnSuccessListener { result ->
                    val pi = result.pendingIntent
                    if (result.hasResolution() && pi != null) {
                        activity.runOnUiThread { activity.launchAuthResolution(pi) }
                    } else {
                        consume(result)
                    }
                }
                .addOnFailureListener { e -> finish(false, describe(e)) }
        } catch (t: Throwable) {
            finish(false, t.message ?: "구글 연결을 시작할 수 없습니다")
        }
    }

    /** 만료된 토큰을 조용히 다시 받아 온다. */
    fun refresh(done: (JSONObject) -> Unit) {
        signIn(scopes().ifEmpty { DEFAULT_SCOPES }, done)
    }

    /** 동의 화면(PendingIntent) 결과 — MainActivity 가 호출한다. */
    fun onResolutionResult(resultCode: Int, data: Intent?) {
        if (pending == null) return
        if (resultCode != Activity.RESULT_OK || data == null) {
            finish(false, "연결이 취소되었습니다")
            return
        }
        try {
            val result = Identity.getAuthorizationClient(activity).getAuthorizationResultFromIntent(data)
            consume(result)
        } catch (e: ApiException) {
            finish(false, describe(e))
        } catch (t: Throwable) {
            finish(false, t.message ?: "연결에 실패했습니다")
        }
    }

    private fun consume(result: AuthorizationResult) {
        val token = result.accessToken
        if (token.isNullOrEmpty()) {
            finish(false, "액세스 토큰을 받지 못했습니다")
            return
        }
        var email = ""
        try {
            email = result.toGoogleSignInAccount()?.email ?: ""
        } catch (t: Throwable) {
            // ID 토큰이 없으면 아래에서 userinfo 로 확인한다
        }
        if (email.isEmpty()) email = fetchEmail(token) ?: ""

        val granted = result.grantedScopes ?: emptyList<String>()
        val merged = (scopes() + granted).distinct()
        prefs.edit()
            .putString("access", token)
            .putLong("exp", System.currentTimeMillis() + 3_300_000L)
            .putString("email", email.ifEmpty { prefs.getString("email", "") ?: "" })
            .putString("scopes", JSONArray(merged).toString())
            .apply()
        finish(true, "")
    }

    fun disconnect() {
        val token = prefs.getString("access", "") ?: ""
        prefs.edit().clear().apply()
        if (token.isEmpty()) return
        Thread {
            try {
                val conn = URL("https://oauth2.googleapis.com/revoke?token=$token").openConnection() as HttpURLConnection
                conn.requestMethod = "POST"
                conn.setRequestProperty("Content-Type", "application/x-www-form-urlencoded")
                conn.connectTimeout = 10_000
                conn.readTimeout = 10_000
                conn.responseCode
                conn.disconnect()
            } catch (t: Throwable) {
                Log.w("GoogleAccount", "토큰 폐기 실패: ${t.message}")
            }
        }.start()
    }

    /* ---------------- 내부 ---------------- */

    private fun finish(ok: Boolean, error: String) {
        val cb = pending ?: return
        pending = null
        val obj = stateJson().put("ok", ok)
        if (!ok) obj.put("error", error)
        cb(obj)
    }

    private fun describe(t: Throwable): String {
        if (t is ApiException) {
            return when (t.statusCode) {
                10 -> "구글 콘솔에 등록된 앱 서명(SHA-1)·패키지와 설치된 앱이 맞지 않습니다. " +
                    "디버그 키 SHA-1 을 Android OAuth 클라이언트에 등록했는지 확인하거나, 고급 설정의 예전 방식으로 연결하세요."
                12500 -> "구글 계정 선택이 취소되었거나 실패했습니다"
                12501 -> "연결이 취소되었습니다"
                7, 8 -> "네트워크 연결을 확인해 주세요"
                16 -> "연결이 취소되었습니다"
                4 -> "구글 계정에 다시 로그인해 주세요"
                else -> "구글 연결 실패 (code ${t.statusCode})" + (t.message?.let { " · $it" } ?: "")
            }
        }
        return t.message ?: "구글 연결에 실패했습니다"
    }

    /** 계정 이메일 표시용 — 토큰으로 userinfo 를 한 번 읽어 온다. */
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
}
