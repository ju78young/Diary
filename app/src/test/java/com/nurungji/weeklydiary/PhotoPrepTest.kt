package com.nurungji.weeklydiary

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * 사진 추가 속도(v1.1.9)의 계산 부분 점검 — 안드로이드 없이 돌아가는 순수 함수만 다룬다.
 * 긴 변 1080px 로 줄이면서 원본을 몇 배로 줄여 디코드하는지, 사진이 몇 도 돌아가는지.
 */
class PhotoPrepTest {

    @Test
    fun `12MP 사진은 절반 크기로 디코드한다`() {
        // 4000×3000 → 2000×1500 로 디코드한 뒤 1080 으로 줄인다 (원본 그대로 디코드하지 않는다)
        assertEquals(2, PhotoPrep.sampleSizeFor(4000, 3000, 1620))
        assertEquals(2, PhotoPrep.sampleSizeFor(3000, 4000, 1620))
    }

    @Test
    fun `48MP 사진은 4분의 1로 디코드한다`() {
        assertEquals(4, PhotoPrep.sampleSizeFor(8000, 6000, 1620))
    }

    @Test
    fun `작은 사진은 원본 그대로 디코드한다`() {
        assertEquals(1, PhotoPrep.sampleSizeFor(1080, 1440, 1620))
        assertEquals(1, PhotoPrep.sampleSizeFor(0, 0, 1620))
    }

    @Test
    fun `긴 변을 1080px 로 맞춘다`() {
        assertEquals(1080 to 810, PhotoPrep.outSize(4000, 3000, 1080))
        assertEquals(810 to 1080, PhotoPrep.outSize(3000, 4000, 1080))
        assertEquals(1080 to 1080, PhotoPrep.outSize(4000, 4000, 1080))
        assertEquals(800 to 600, PhotoPrep.outSize(800, 600, 1080))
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
        val (w, h) = PhotoPrep.outSize(4000, 3000, 1080)
        val rotate = PhotoPrep.rotationOf(6)
        val turned = if (rotate == 90 || rotate == 270) h to w else w to h
        assertEquals(810 to 1080, turned)
    }

    /* ---------- v1.2.3 — 월별 메모는 원본 해상도·화질 유지 ---------- */

    @Test
    fun `일간은 1080px, 월별 메모는 원본 크기`() {
        assertEquals(1080, PhotoPrep.maxSideFor(PhotoPrep.MODE_DAILY))
        assertEquals(0, PhotoPrep.maxSideFor(PhotoPrep.MODE_MEMO))
        // 월별 메모는 1440×3088 캡처도, 4000×3000 사진도 한 픽셀도 줄이지 않는다
        assertEquals(1440 to 3088, PhotoPrep.outSize(1440, 3088, PhotoPrep.maxSideFor(PhotoPrep.MODE_MEMO)))
        assertEquals(4000 to 3000, PhotoPrep.outSize(4000, 3000, PhotoPrep.maxSideFor(PhotoPrep.MODE_MEMO)))
    }

    @Test
    fun `줄일지 여부를 모드로 가른다`() {
        assertTrue(PhotoPrep.shouldShrink(1440, 3088, PhotoPrep.MODE_DAILY))
        assertFalse(PhotoPrep.shouldShrink(1440, 3088, PhotoPrep.MODE_MEMO))
        assertFalse(PhotoPrep.shouldShrink(4000, 3000, PhotoPrep.MODE_MEMO))
        // 이미 작은 사진은 일간이라도 원본 그대로 넘긴다
        assertFalse(PhotoPrep.shouldShrink(800, 600, PhotoPrep.MODE_DAILY))
        assertFalse(PhotoPrep.shouldShrink(0, 0, PhotoPrep.MODE_DAILY))
    }

    @Test
    fun `월별 메모는 원본 해상도로 디코드한다`() {
        // 12MP 사진도 월별 메모면 inSampleSize 1(원본 픽셀)로 디코드해야 화질이 남는다
        assertEquals(1, PhotoPrep.sampleSizeFor(4000, 3000, 0))
        assertEquals(3000 to 4000, PhotoPrep.outSize(3000, 4000, PhotoPrep.maxSideFor(PhotoPrep.MODE_MEMO)))
    }
}
