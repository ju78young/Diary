package com.nurungji.weeklydiary

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

/** 앱 안 자동 업데이트의 순수 JVM 점검 (v1.5.5). */
class UpdateCheckerTest {

    @get:Rule
    val tmp = TemporaryFolder()

    @Test
    fun `버전 비교 - 자리수가 늘어도 숫자로 비교한다`() {
        assertTrue(UpdateChecker.isNewer("1.5.5", "1.5.4"))
        assertTrue(UpdateChecker.isNewer("v1.5.10", "1.5.9"))
        assertTrue(UpdateChecker.isNewer("1.6", "1.5.99"))
        assertFalse(UpdateChecker.isNewer("1.5.04", "1.5.4"))
        assertFalse(UpdateChecker.isNewer("1.5.4", "1.5.4"))
        assertFalse(UpdateChecker.isNewer("", "1.5.4"))
    }

    @Test
    fun `버전 문자에서 숫자만 읽는다`() {
        assertEquals(listOf(1, 5, 5), UpdateChecker.parseVersion("v1.5.5"))
        assertEquals(listOf(2, 0), UpdateChecker.parseVersion("릴리스 2.0"))
        assertTrue(UpdateChecker.parseVersion(null).isEmpty())
    }

    @Test
    fun `릴리즈 응답에서 APK 와 SHA-256 을 고른다`() {
        val payload = JSONObject(
            """
            {
              "tag_name": "v1.5.5",
              "name": "v1.5.5 — 자동 업데이트",
              "html_url": "https://github.com/ju78young/Diary/releases/tag/v1.5.5",
              "assets": [
                {"name":"Nurungji-Diary-PC-Setup-v1.5.5.exe","browser_download_url":"https://github.com/ju78young/Diary/releases/download/v1.5.5/setup.exe","size":100,"digest":"sha256:abc"},
                {"name":"Nurungji-Weekly-Diary-v1.5.5-debug.apk","browser_download_url":"https://github.com/ju78young/Diary/releases/download/v1.5.5/app.apk","size":200,"digest":"sha256:DEF"}
              ]
            }
            """.trimIndent()
        )
        val info = UpdateChecker.normalize(payload, "1.5.4")
        assertTrue(info.getBoolean("ok"))
        assertTrue(info.getBoolean("newer"))
        assertEquals("1.5.5", info.getString("latest"))
        val asset = info.getJSONObject("asset")
        assertEquals("Nurungji-Weekly-Diary-v1.5.5-debug.apk", asset.getString("name"))
        assertEquals(200L, asset.getLong("size"))
        assertEquals("def", asset.getString("sha256"))
    }

    @Test
    fun `APK 가 없는 릴리즈는 설치할 파일이 없다`() {
        val payload = JSONObject("""{"tag_name":"v1.5.6","assets":[{"name":"x.zip","browser_download_url":"https://example.com/x.zip"}]}""")
        val info = UpdateChecker.normalize(payload, "1.5.5")
        assertTrue(info.getBoolean("newer"))
        assertTrue(info.isNull("asset"))
    }

    @Test
    fun `크기와 SHA-256 이 맞아야 통과한다`() {
        val f = tmp.newFile("a.apk")
        f.writeBytes(byteArrayOf(1, 2, 3, 4))
        val sha = UpdateChecker.sha256(f)
        assertEquals("9f64a747e1b97f131fabb6b447296c9b6f0201e79fb3c5356e6c77e89b6a806a", sha)
        assertTrue(UpdateChecker.verify(f, 4, sha).first)
        assertFalse(UpdateChecker.verify(f, 5, sha).first)
        assertFalse(UpdateChecker.verify(f, 4, "00").first)
        assertTrue(UpdateChecker.verify(f, 4, "").first)   // SHA-256 이 없어도 크기 기록이 있으면 통과
    }

    @Test
    fun `저장소 밖 주소는 내려받지 않는다`() {
        val dest = tmp.newFile("b.apk")
        val (ok, why) = UpdateChecker.download("https://example.com/evil.apk", dest, 10, "")
        assertFalse(ok)
        assertTrue(why.contains("주소"))
    }

    @Test
    fun `릴리즈 JSON 이 아니면 안내 문구만 남긴다`() {
        val payload = JSONObject("""{"message":"Not Found"}""")
        val info = UpdateChecker.normalize(payload, "1.5.5")
        assertNotNull(info.getString("name"))
        assertFalse(info.getBoolean("newer"))
    }
}
