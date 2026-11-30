package com.nurungji.weeklydiary

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** OCR 전처리(여백 패딩·확대) 계산 (v1.3.6). */
class OcrPrepTest {

    @Test
    fun `제보한 꽉 자른 캡처 - 해상도는 그대로 두고 사방에 여백을 넣는다`() {
        val p = OcrPrep.plan(2048, 335)
        assertEquals(1f, p.scale, 0.001f)
        assertEquals(2048, p.scaledW)
        assertEquals(335, p.scaledH)
        assertTrue("여백은 사진 높이의 15%", p.padY >= 50)
        assertEquals(2048 + p.padX * 2, p.outW)
        assertEquals(335 + p.padY * 2, p.outH)
    }

    @Test
    fun `작은 캡처는 글자가 커지도록 키운다`() {
        val p = OcrPrep.plan(600, 80)
        assertTrue("짧은 변이 240px 보다 작으면 키운다", p.scale > 1f)
        assertTrue(p.scaledH > 80)
        assertTrue(p.scale <= OcrPrep.MAX_SCALE)
    }

    @Test
    fun `아주 큰 캡처는 키우지 않고 상한 안에 둔다`() {
        val p = OcrPrep.plan(6000, 1200)
        assertTrue("키우지는 않는다", p.scale <= 1f)
        assertTrue("한 변 4096px 이하", p.outW <= OcrPrep.MAX_SIDE)
        assertTrue("여백도 남아 있다", p.padX > 0)
    }

    @Test
    fun `여백은 최소 32px 은 남긴다`() {
        val p = OcrPrep.plan(400, 300)
        assertTrue(p.padX >= OcrPrep.MIN_PAD && p.padY >= OcrPrep.MIN_PAD)
        assertTrue(OcrPrep.isPadded(p))
    }

    @Test
    fun `잘못된 크기라도 터지지 않는다`() {
        val p = OcrPrep.plan(0, 0)
        assertEquals(1, p.outW - p.padX * 2)
        assertTrue(p.padX > 0)
    }
}
