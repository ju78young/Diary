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

    /* ---------- v1.3.6 — 실제 제보 캡처에서 나온 표기들 ---------- */

    @Test
    fun `큰 총액 아래 수익금 줄 - 총액을 고르고 수익금은 뺀다`() {
        val text = """
            128,340,912원
            + 32,560,408원 (25.41%)
        """.trimIndent()

        val r = AmountParser.parse(text)
        assertEquals(128_340_912L, r.total?.value)
        val change = r.all.first { it.value == 32_560_408L }
        assertTrue("수익금 줄은 손익 줄로 표시", change.flagged)
        assertTrue("수익금 줄 점수가 더 낮다", change.score < (r.total?.score ?: 0))
    }

    @Test
    fun `빼기 수익금 줄도 총액으로 쓰지 않는다`() {
        val text = """
            128,340,912원
            - 32,560,408원 (-25.41%)
        """.trimIndent()
        val r = AmountParser.parse(text)
        assertEquals(128_340_912L, r.total?.value)
    }

    @Test
    fun `수익금 줄만 있는 캡처에서는 총액을 만들지 않는다`() {
        val r = AmountParser.parse("+ 32,560,408원 (25.41%)")
        assertNull("손익 줄을 총액으로 밀어 넣지 않는다", r.total)
    }

    @Test
    fun `OCR 이 쉼표를 점으로 읽어도 한 금액으로 읽는다`() {
        // 래피드OCR 이 실제로 돌려준 문자열
        assertEquals(128_340_912L, AmountParser.parse("128.340,912号").total?.value)
        assertEquals(128_340_912L, AmountParser.parse("128,340.912号").total?.value)
        assertEquals(128_340_912L, AmountParser.parse("128.340.912원").total?.value)
    }

    @Test
    fun `쉼표 뒤에 공백이 끼거나 쉼표가 사라져도 읽는다`() {
        assertEquals(128_340_912L, AmountParser.parse("128, 340, 912원").total?.value)
        assertEquals(128_340_912L, AmountParser.parse("128 340 912 원").total?.value)
        assertEquals(128_340_912L, AmountParser.parse("128340912").total?.value)
        assertEquals(128_340_912L, AmountParser.parse("128340912원").total?.value)
    }

    @Test
    fun `원이 월이나 号로 잘못 읽혀도 금액으로 본다`() {
        assertEquals(128_340_912L, AmountParser.parse("128,340,912 월").total?.value)
        assertEquals(128_340_912L, AmountParser.parse("128,340,912号").total?.value)
    }

    @Test
    fun `0과 1을 O와 l로 잘못 읽어도 되살린다`() {
        assertEquals(128_340_912L, AmountParser.parse("128,34O,9l2원").total?.value)
        assertEquals(128_340_912L, AmountParser.parse("128.34O.9l2원").total?.value)
    }

    @Test
    fun `조각난 한 줄을 그대로 받아도 읽는다`() {
        // 레이아웃 병합이 만든 줄 그대로
        assertEquals(128_340_912L, AmountParser.parse("128,340,，912").total?.value)
        assertEquals(128_340_912L, AmountParser.parse("128. 340, 912").total?.value)
    }

    @Test
    fun `글자가 큰 줄을 총액으로 고른다`() {
        val page = AmountParser.Page(
            listOf(
                AmountParser.Row("128,340,912", height = 320, variant = 0),
                AmountParser.Row("32,560,408 (25.41%)", height = 170, variant = 0)
            )
        )
        assertEquals(128_340_912L, AmountParser.parse(page).total?.value)
        // 총액이 작은 글씨여도 손익 줄(부호·%)은 총액이 되지 않는다
        val page2 = AmountParser.Page(
            listOf(
                AmountParser.Row("128,340,912", height = 120, variant = 0),
                AmountParser.Row("+ 181,560,408 (25.41%)", height = 180, variant = 0)
            )
        )
        assertEquals(128_340_912L, AmountParser.parse(page2).total?.value)
    }

    @Test
    fun `여러 판에서 같은 값이 나오면 그 값을 더 믿는다`() {
        val page = AmountParser.Page(
            listOf(
                AmountParser.Row("128,340,912", height = 320, variant = 0),
                AmountParser.Row("128,340,912", height = 320, variant = 1),
                AmountParser.Row("181,560,408", height = 170, variant = 1)
            )
        )
        val r = AmountParser.parse(page)
        assertEquals(128_340_912L, r.total?.value)
        assertEquals(2, r.all.first { it.value == 128_340_912L }.support)
    }

    @Test
    fun `한 줄에 퇴직연금과 ISA가 같이 있어도 금액 옆 이름을 따른다`() {
        val r = AmountParser.parse("퇴직연금 48,500,000원   ISA 8,750,000원")
        assertEquals(48_500_000L, r.pension?.value)
        assertEquals(8_750_000L, r.isa?.value)
    }

    @Test
    fun `수익률 숫자와 날짜는 금액으로 쓰지 않는다`() {
        val r = AmountParser.parse("수익률 25.41%\n2026.11.30\n총자산 128,340,912원")
        assertEquals(128_340_912L, r.total?.value)
        assertTrue(r.all.none { it.value == 3406L || it.value == 20261130L })
    }
}
