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

    /** 진짜 zip 한 개 — APK 자리에 놓고 확인한다 (v1.6.0 부터 zip 모양도 본다) */
    private fun zipFile(name: String): java.io.File {
        val f = tmp.newFile(name)
        java.util.zip.ZipOutputStream(f.outputStream()).use { z ->
            z.putNextEntry(java.util.zip.ZipEntry("AndroidManifest.xml"))
            z.write(byteArrayOf(1, 2, 3, 4))
            z.closeEntry()
        }
        return f
    }

    @Test
    fun `크기와 SHA-256 이 맞아야 통과한다`() {
        val f = zipFile("a.apk")
        val size = f.length()
        val sha = UpdateChecker.sha256(f)
        assertTrue(UpdateChecker.verify(f, size, sha).first)
        assertFalse(UpdateChecker.verify(f, size + 1, sha).first)
        assertFalse(UpdateChecker.verify(f, size, "00").first)
        assertTrue(UpdateChecker.verify(f, size, "").first)   // SHA-256 이 없어도 크기 기록이 있으면 통과
        assertFalse(UpdateChecker.verify(f, 0, "").first)     // 크기 기록도 없으면 설치하지 않는다
    }

    @Test
    fun `압축이 깨진 파일은 설치하지 않는다`() {
        val f = tmp.newFile("broken.apk")
        f.writeBytes(byteArrayOf(1, 2, 3, 4, 5, 6))
        val (ok, why) = UpdateChecker.verify(f, f.length(), "")
        assertFalse(ok)
        assertTrue(why.contains("손상") || why.contains("압축"))
    }

    @Test
    fun `릴리즈 페이지 주소에서 태그를 읽는다`() {
        assertEquals("v1.6.0", UpdateChecker.tagFromLocation(
            "https://github.com/ju78young/Diary/releases/tag/v1.6.0"))
        assertEquals("", UpdateChecker.tagFromLocation("https://github.com/login?return_to=x"))
        assertEquals("", UpdateChecker.tagFromLocation(null))
    }

    @Test
    fun `릴리즈 페이지 HTML 에서 내려받을 파일 목록을 읽는다`() {
        val html = """
            <ul>
              <li><a href="/ju78young/Diary/releases/download/v1.6.0/Nurungji-Diary-PC-Setup-v1.6.0.exe" rel="nofollow">x</a></li>
              <li><a href="/ju78young/Diary/releases/download/v1.6.0/Nurungji-Weekly-Diary-v1.6.0-debug.apk" rel="nofollow">y</a></li>
              <li><a href="/ju78young/Diary/releases/download/v1.6.0/Nurungji-Weekly-Diary-v1.6.0-debug.apk" rel="nofollow">dup</a></li>
            </ul>
        """.trimIndent()
        val assets = UpdateChecker.assetsFromHtml(html)
        assertEquals(2, assets.length())
        val apk = assets.getJSONObject(1)
        assertEquals("Nurungji-Weekly-Diary-v1.6.0-debug.apk", apk.getString("name"))
        assertEquals("https://github.com/ju78young/Diary/releases/download/v1.6.0/Nurungji-Weekly-Diary-v1.6.0-debug.apk",
            apk.getString("browser_download_url"))
        assertEquals(0L, apk.getLong("size"))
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
