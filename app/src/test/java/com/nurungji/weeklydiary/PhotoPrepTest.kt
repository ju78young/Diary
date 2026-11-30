package com.nurungji.weeklydiary

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * 사진 준비(v1.3.3)의 계산 부분 점검 — 안드로이드 없이 돌아가는 순수 함수만 다룬다.
 * 일간·계좌 사진도 월별 메모처럼 원본 해상도·화질로 담고, 48MP 같은 아주 큰 사진만
 * 긴 변 3840px 로 줄여 메모리 부족을 막는다.
 */
class PhotoPrepTest {

    @Test
    fun `12MP 사진도 원본 해상도로 디코드한다`() {
        // 4000×3000 은 원본 화질 구간 — inSampleSize 1 (한 픽셀도 버리지 않는다)
        assertEquals(1, PhotoPrep.sampleSizeFor(4000, 3000, 0))
        assertEquals(1, PhotoPrep.sampleSizeFor(3000, 4000, 0))
    }

    @Test
    fun `원본 화질 상한을 넘는 사진만 절반씩 줄여 디코드한다`() {
        // 48MP(8000×6000) → 4000×3000(12MP)으로 디코드한 뒤 상한에 맞춘다
        assertEquals(2, PhotoPrep.decodeSampleFor(8000, 6000))
        assertEquals(2, PhotoPrep.decodeSampleFor(6000, 8000))
        // 24MP(6000×4000)도 16MP 상한을 넘으므로 절반으로 — 3000×2000
        assertEquals(2, PhotoPrep.decodeSampleFor(6000, 4000))
        // 108MP(12000×9000)은 4분의 1 → 3000×2250
        assertEquals(4, PhotoPrep.decodeSampleFor(12000, 9000))
        // 폰 사진 대부분(12MP·4000×3000)과 캡처는 그대로 디코드
        assertEquals(1, PhotoPrep.decodeSampleFor(4000, 3000))
        assertEquals(1, PhotoPrep.decodeSampleFor(1440, 3088))
        assertEquals(1, PhotoPrep.decodeSampleFor(0, 0))
    }

    @Test
    fun `작은 사진은 원본 그대로 디코드한다`() {
        assertEquals(1, PhotoPrep.sampleSizeFor(1080, 1440, 0))
        assertEquals(1, PhotoPrep.sampleSizeFor(0, 0, 0))
    }

    @Test
    fun `maxSide 0 이면 크기를 바꾸지 않는다`() {
        assertEquals(4000 to 3000, PhotoPrep.outSize(4000, 3000, 0))
        assertEquals(1440 to 3088, PhotoPrep.outSize(1440, 3088, 0))
    }

    @Test
    fun `상한을 넘으면 긴 변을 4096 으로 맞춘다`() {
        assertEquals(4096 to 3072, PhotoPrep.outSize(8000, 6000, PhotoPrep.MAX_ORIGINAL_SIDE))
        assertEquals(3072 to 4096, PhotoPrep.outSize(6000, 8000, PhotoPrep.MAX_ORIGINAL_SIDE))
        assertEquals(800 to 600, PhotoPrep.outSize(800, 600, PhotoPrep.MAX_ORIGINAL_SIDE))
    }

    @Test
    fun `EXIF 방향을 회전 각도로 읽는다`() {
        assertEquals(0, PhotoPrep.rotationOf(1))
        assertEquals(0, PhotoPrep.rotationOf(2))
        assertEquals(180, PhotoPrep.rotationOf(3))
        assertEquals(180, PhotoPrep.rotationOf(4))
        assertEquals(90, PhotoPrep.rotationOf(5))
        assertEquals(90, PhotoPrep.rotationOf(6))
        assertEquals(270, PhotoPrep.rotationOf(7))
        assertEquals(270, PhotoPrep.rotationOf(8))
    }

    @Test
    fun `좌우로 뒤집는 방향을 구분한다`() {
        assertTrue(PhotoPrep.mirroredOf(2))
        assertTrue(PhotoPrep.mirroredOf(4))
        assertTrue(PhotoPrep.mirroredOf(5))
        assertTrue(PhotoPrep.mirroredOf(7))
        assertFalse(PhotoPrep.mirroredOf(1))
        assertFalse(PhotoPrep.mirroredOf(3))
        assertFalse(PhotoPrep.mirroredOf(6))
        assertFalse(PhotoPrep.mirroredOf(8))
    }

    @Test
    fun `세로 사진이 가로로 눕지 않게 돌린다`() {
        // orientation 6 = 시계 방향 90도 → 가로로 찍힌 파일이 세로로 선다
        val (w, h) = PhotoPrep.outSize(4000, 3000, 0)
        val rotate = PhotoPrep.rotationOf(6)
        val turned = if (rotate == 90 || rotate == 270) h to w else w to h
        assertEquals(3000 to 4000, turned)
    }

    /* ---------- v1.3.3 — 일간 사진도 원본 해상도·화질 ---------- */

    @Test
    fun `일간·월별 메모 모두 원본 크기를 유지한다`() {
        assertEquals(0, PhotoPrep.maxSideFor(PhotoPrep.MODE_DAILY))
        assertEquals(0, PhotoPrep.maxSideFor(PhotoPrep.MODE_MEMO))
        // 캡처(1440×3088)도 12MP 사진(4000×3000)도 한 픽셀도 줄이지 않는다
        assertEquals(1440 to 3088, PhotoPrep.outSize(1440, 3088, PhotoPrep.maxSideFor(PhotoPrep.MODE_DAILY)))
        assertEquals(4000 to 3000, PhotoPrep.outSize(4000, 3000, PhotoPrep.maxSideFor(PhotoPrep.MODE_DAILY)))
    }

    @Test
    fun `원본 화질 상한을 넘는 사진만 줄인다`() {
        // 폰 사진 대부분(12MP)과 캡처는 그대로 — 화질 손실 없음
        assertFalse(PhotoPrep.shouldShrink(4000, 3000, PhotoPrep.MODE_DAILY))
        assertFalse(PhotoPrep.shouldShrink(1440, 3088, PhotoPrep.MODE_DAILY))
        assertFalse(PhotoPrep.shouldShrink(4096, 2160, PhotoPrep.MODE_DAILY))
        // 48MP·108MP 처럼 메모리를 크게 쓰는 사진만 줄인다
        assertTrue(PhotoPrep.shouldShrink(8000, 6000, PhotoPrep.MODE_DAILY))
        assertTrue(PhotoPrep.shouldShrink(12000, 9000, PhotoPrep.MODE_DAILY))
        assertFalse(PhotoPrep.shouldShrink(0, 0, PhotoPrep.MODE_DAILY))
    }

    @Test
    fun `다시 담을 때의 목표 긴 변을 고른다`() {
        assertEquals(0, PhotoPrep.originalTargetSide(4000, 3000))          // 원본 그대로
        assertEquals(0, PhotoPrep.originalTargetSide(1440, 3088))
        assertEquals(PhotoPrep.MAX_ORIGINAL_SIDE, PhotoPrep.originalTargetSide(8000, 6000))
    }

    @Test
    fun `다시 담는 화질은 원본에 가까운 95`() {
        assertEquals(95, PhotoPrep.ORIGINAL_QUALITY)
        assertEquals(PhotoPrep.ORIGINAL_QUALITY, PhotoPrep.MEMO_QUALITY)
    }
}
