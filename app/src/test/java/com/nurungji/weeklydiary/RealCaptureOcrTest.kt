package com.nurungji.weeklydiary

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * 실제 제보 캡처 2장으로 만든 테스트 (v1.3.6).
 *
 *  - `full`  전체 캡처 — 위에 큰 총액 `128,340,912원`, 아래 빨간 수익금 `+ 32,560,408원 (25.41%)`
 *  - `tight` 총액 줄만 꽉 자른 캡처 — 글자가 사진 위아래 끝에 닿는다
 *
 * 두 장을 OCR 엔진(래피드OCR)으로 읽은 실제 결과를 `src/test/resources/ocr/real_captures.tsv` 에
 * 그대로 적어 두었다(좌표 포함). 앱에서는 같은 자리에 ML Kit 결과가 들어오므로,
 * 이 테스트는 "OCR 이 이렇게 읽어 왔을 때 파이프라인이 128,340,912 을 고르는가"를 검증한다.
 */
class RealCaptureOcrTest {

    private data class Fx(val case: String, val variant: Int, val item: OcrLayout.Item)

    private fun load(): List<Fx> {
        val stream = javaClass.classLoader!!.getResourceAsStream("ocr/real_captures.tsv")
            ?: error("테스트 자료(ocr/real_captures.tsv)를 찾지 못했습니다")
        val out = ArrayList<Fx>()
        stream.bufferedReader().forEachLine { line ->
            if (line.isBlank() || line.startsWith("#")) return@forEachLine
            val c = line.split('\t')
            if (c.size < 7) return@forEachLine
            out.add(
                Fx(
                    case = c[0],
                    variant = c[1].toInt(),
                    item = OcrLayout.Item(c[2], c[3].toInt(), c[4].toInt(), c[5].toInt(), c[6].toInt())
                )
            )
        }
        return out
    }

    /** 한 캡처의 판(變形)들을 레이아웃 병합 → 파서로 넘긴다 (앱의 OcrReader 와 같은 순서) */
    private fun analyze(case: String): AmountParser.Result {
        val fx = load().filter { it.case == case }
        val rows = ArrayList<AmountParser.Row>()
        val texts = ArrayList<String>()
        for (variant in fx.map { it.variant }.distinct()) {
            val items = fx.filter { it.variant == variant }.map { it.item }
            val merged = OcrLayout.rows(items)
            rows.addAll(merged.map { AmountParser.Row(it.text, it.height, variant) })
            texts.add(merged.joinToString("\n") { it.text })
        }
        return AmountParser.parse(AmountParser.Page(rows, texts))
    }

    @Test
    fun `전체 캡처 - 아래 수익금 줄이 아니라 큰 총액 128,340,912 을 고른다`() {
        val r = analyze("full")
        assertEquals(128_340_912L, r.total?.value)
        // 수익금(+32,560,408원, 25.41%)은 후보에는 남되 총액이 되지 않는다
        val change = r.all.firstOrNull { it.value == 32_560_408L }
        assertNotNull("수익금 줄도 후보로는 잡혀야 한다", change)
        assertTrue("수익금 줄은 손익 줄로 표시된다", change!!.flagged)
        assertTrue("수익금 줄 점수는 총액보다 낮다", change.score < (r.total?.score ?: 0))
    }

    @Test
    fun `꽉 자른 캡처 - 조각난 숫자를 붙여 128,340,912 으로 읽는다`() {
        val r = analyze("tight")
        assertEquals(128_340_912L, r.total?.value)
    }

    @Test
    fun `두 캡처 모두 같은 금액을 읽는다`() {
        assertEquals(analyze("full").total?.value, analyze("tight").total?.value)
    }

    @Test
    fun `자료 파일이 두 캡처를 모두 담고 있다`() {
        val cases = load().map { it.case }.distinct().sorted()
        assertEquals(listOf("full", "tight"), cases)
        assertTrue("판(變形)마다 조각이 있어야 한다", load().groupBy { it.case }.values.all { it.size >= 3 })
        // 테스트 자료가 실제 첨부 사진을 가리키는지 확인 (주석)
        val src = File("src/test/resources/ocr/real_captures.tsv")
        if (src.exists()) {
            val head = src.readText()
            assertTrue(head.contains("16334-f919cb686f854b928c3a510f97c1aafd.jpg"))
            assertTrue(head.contains("16265-9a9c2f17aa294f7e99f20592fba9b3a5.jpg"))
        }
    }
}
