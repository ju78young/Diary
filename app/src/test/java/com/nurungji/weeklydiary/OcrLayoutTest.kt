package com.nurungji.weeklydiary

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** OCR 이 조각낸 글자를 화면 한 줄로 되붙이는 계산 (v1.3.6). */
class OcrLayoutTest {

    private fun item(text: String, left: Int, top: Int, right: Int, bottom: Int) =
        OcrLayout.Item(text, left, top, right, bottom)

    @Test
    fun `한 줄에 흩어진 숫자 조각을 왼쪽부터 이어 붙인다`() {
        // 꽉 자른 캡처를 OCR 이 세 조각으로 나눠 준 실제 모양
        val rows = OcrLayout.rows(
            listOf(
                item("，912", 1111, 0, 1995, 404),
                item("128,", 31, 48, 610, 363),
                item("340,", 600, 53, 1172, 359)
            )
        )
        assertEquals(1, rows.size)
        assertEquals("128,340,，912", rows[0].text)
        assertEquals(404, rows[0].height)
        assertEquals(31, rows[0].left)
        assertEquals(1995, rows[0].right)
    }

    @Test
    fun `위아래 두 줄은 한 줄로 합치지 않는다`() {
        val rows = OcrLayout.rows(
            listOf(
                item("128,340,912", 249, 232, 2078, 550),
                item("32,560,408 (25.41%)", 501, 639, 2190, 807),
                item("+", 326, 672, 420, 765)
            )
        )
        assertEquals(2, rows.size)
        assertEquals("128,340,912", rows[0].text)          // 위 → 아래
        assertEquals("+ 32,560,408 (25.41%)", rows[1].text) // 같은 행의 + 와 수익금은 한 줄
    }

    @Test
    fun `줄 높이는 그 줄에서 가장 큰 조각을 따른다`() {
        val rows = OcrLayout.rows(
            listOf(
                item("총자산", 0, 0, 100, 40),
                item("12,340,000원", 120, -10, 400, 60)
            )
        )
        assertEquals(1, rows.size)
        assertEquals(70, rows[0].height)
    }

    @Test
    fun `빈 조각은 버리고 좌표 없는 조각이 섞여도 버티다`() {
        val rows = OcrLayout.rows(listOf(item("  ", 0, 0, 10, 10), item("1,000,000원", 0, 0, 90, 30)))
        assertEquals(1, rows.size)
        assertEquals("1,000,000원", rows[0].text)
        assertTrue(OcrLayout.rows(emptyList()).isEmpty())
    }

    @Test
    fun `멀리 떨어진 조각은 띄어 쓴다`() {
        val rows = OcrLayout.rows(
            listOf(
                item("총액", 0, 0, 60, 40),
                item("12,340,000원", 400, 0, 700, 40)
            )
        )
        assertEquals("총액 12,340,000원", rows[0].text)
        assertFalse(rows[0].text.contains("총액12"))
    }
}
