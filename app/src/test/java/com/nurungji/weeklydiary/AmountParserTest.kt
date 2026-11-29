package com.nurungji.weeklydiary

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 계좌 캡처 OCR 금액 파서 단위 테스트 (순수 JVM). */
class AmountParserTest {

    @Test
    fun `퇴직연금 캡처 - 라벨이 값 위에 있어도 읽는다`() {
        val text = """
            퇴직연금
            DC형 퇴직연금
            총 평가금액
            45,230,000원
            전일 대비
            +123,456원
            수익률
            1.24%
        """.trimIndent()

        val r = AmountParser.parse(text)
        assertEquals(45_230_000L, r.pension?.value)
        assertNull("전일 대비 금액은 총액으로 쓰지 않는다", r.total)
    }

    @Test
    fun `한 화면에 퇴직연금과 ISA가 같이 있어도 각각 잡는다`() {
        val text = """
            퇴직연금
            총 평가금액 45,230,000원
            ISA 계좌
            총 평가금액 8,750,000원
        """.trimIndent()

        val r = AmountParser.parse(text)
        assertEquals(45_230_000L, r.pension?.value)
        assertEquals(8_750_000L, r.isa?.value)
    }

    @Test
    fun `총자산과 예수금 - 큰 금액을 총액으로 고른다`() {
        val text = """
            MY 자산
            총자산
            12,340,000원
            예수금 1,234,567원
        """.trimIndent()

        val r = AmountParser.parse(text)
        assertEquals(12_340_000L, r.total?.value)
        assertEquals("총자산", r.total?.label)
    }

    @Test
    fun `억·만 표기를 원 단위로 환산한다`() {
        assertEquals(123_450_000L, AmountParser.parse("총자산 1억 2,345만원").total?.value)
        assertEquals(300_000_000L, AmountParser.parse("총 평가금액 3억원").total?.value)
        assertEquals(45_000_000L, AmountParser.parse("퇴직연금 4,500만원").pension?.value)
    }

    @Test
    fun `원 접두 기호와 콤마 없는 숫자도 읽는다`() {
        assertEquals(8_750_000L, AmountParser.parse("ISA 계좌\n₩ 8,750,000").isa?.value)
        assertEquals(12_340_000L, AmountParser.parse("총평가금액\n12340000").total?.value)
    }

    @Test
    fun `손익·매입금액 같은 숫자는 총액 후보에서 밀린다`() {
        val text = """
            매입금액 5,000,000원
            평가금액 4,800,000원
            평가손익 -200,000원
        """.trimIndent()

        val r = AmountParser.parse(text)
        assertEquals(4_800_000L, r.total?.value)
    }

    @Test
    fun `계좌 캡처에 금액이 없으면 아무 칸도 채우지 않는다`() {
        val r = AmountParser.parse("로그인 성공\n잔액 조회 실패\n다시 시도해 주세요")
        assertTrue(r.isEmpty)
        assertNull(r.total)
        assertNull(r.pension)
        assertNull(r.isa)
    }

    @Test
    fun `ISA 라벨은 대소문자를 가리지 않는다`() {
        val r = AmountParser.parse("isa 계좌 8,700,000원")
        assertEquals(8_700_000L, r.isa?.value)
    }

    @Test
    fun `후보 목록은 점수 순으로 정리된다`() {
        val text = """
            총 평가금액 58,300,000원
            퇴직연금 48,500,000원
            ISA 8,750,000원
            전일 대비 +550,000원
        """.trimIndent()

        val r = AmountParser.parse(text)
        assertEquals(58_300_000L, r.total?.value)
        assertEquals(48_500_000L, r.pension?.value)
        assertEquals(8_750_000L, r.isa?.value)
        assertNotNull(r.all.firstOrNull())
        assertTrue("후보 목록", r.all.size in 3..8)
        assertTrue("점수 내림차순", r.all.zipWithNext().all { (a, b) -> a.score >= b.score })
    }

    @Test
    fun `세 자리 콤마가 없는 소액·수량은 무시한다`() {
        val r = AmountParser.parse("보유 수량 120주\n평단가 8,500원")
        assertNull(r.total)
        assertEquals(null, r.pension)
    }
}
