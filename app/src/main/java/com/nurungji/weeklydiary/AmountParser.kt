package com.nurungji.weeklydiary

/**
 * OCR 로 읽은 한국어 계좌 캡처 텍스트에서 금액 후보를 골라 내는 파서.
 *
 * Android·ML Kit 에 의존하지 않는 순수 코틀린이라 JVM 단위 테스트로 그대로 검증한다.
 * (app/src/test/java/com/nurungji/weeklydiary/AmountParserTest.kt)
 *
 * 다루는 표기
 *  - 12,340,000원 / 12340000원 / 12,340,000 원
 *  - ₩12,340,000 / KRW 12,340,000
 *  - 1억 2,345만원 / 1억2,345만 / 3억원 / 45,000,000
 *  - 라벨이 값 위 줄에 따로 있는 표 형태(값만 있는 줄은 바로 윗줄 라벨을 물려받는다)
 */
object AmountParser {

    /** 금액 후보 하나. label 은 그 줄(또는 물려받은 윗줄)에서 찾은 항목 이름이다. */
    data class Hit(
        val value: Long,
        val raw: String,
        val label: String,
        val line: String,
        val score: Int
    )

    /** 파싱 결과. total·pension·isa 는 각 칸에 바로 넣을 수 있는 최선 후보. */
    data class Result(
        val total: Hit?,
        val pension: Hit?,
        val isa: Hit?,
        val all: List<Hit>
    ) {
        val isEmpty: Boolean get() = total == null && pension == null && isa == null
    }

    /* ---------- 항목 이름 ---------- */

    private val TOTAL_LABELS = listOf(
        "총평가금액", "총 평가금액", "평가금액", "총자산", "총 자산", "자산총액",
        "순자산", "총잔고", "예수금", "잔고", "총액", "합계", "평가 금액"
    )
    private val PENSION_LABELS = listOf(
        "퇴직연금", "개인형IRP", "IRP", "연금저축", "DC형", "DB형", "퇴직연금DC", "퇴직연금DB"
    )
    private val ISA_LABELS = listOf("ISA", "중개형ISA", "중개형 ISA")

    /** 금액은 맞지만 계좌 잔액이 아닌 숫자(손익·수익률·거래 금액) */
    private val NEGATIVE = listOf(
        "수익률", "평가손익", "평가손실", "평가이익", "수익금", "이익금", "손실", "이익",
        "매입", "매도", "주문", "체결", "출금", "입금", "이자", "세금", "수수료",
        "전일대비", "전일 대비", "대비", "변동", "배당", "원천징수", "한도", "신용"
    )

    /* ---------- 숫자 표기 ---------- */

    private val EOK = Regex("""(\d{1,3})\s*억(?:\s*(\d{1,4}(?:,\d{3})*)\s*만?)?""")
    private val MAN = Regex("""(\d{1,3}(?:,\d{3})+|\d{1,6})\s*만\s*원?""")
    private val WON = Regex("""(?:KRW\s*)?(\d{1,3}(?:,\d{3})+|\d{1,12})\s*원""")
    private val WON_PREFIX = Regex("""₩\s*(\d{1,3}(?:,\d{3})+|\d{1,12})""")
    private val BARE = Regex("""(?<![\d,])(\d{1,3}(?:,\d{3}){2,})(?![\d,])""")
    /** 콤마 없는 7자리 이상 숫자(1,000,000 이상)만 — 계좌번호·날짜와 헷갈리지 않게 */
    private val PLAIN = Regex("""(?<![\d,])(\d{7,12})(?![\d,])""")

    private fun digits(s: String): Long = s.replace(",", "").replace(" ", "").toLongOrNull() ?: 0L

    private class Token(val start: Int, val end: Int, val value: Long, val raw: String)

    /** 한 줄에서 금액 토큰을 뽑는다. 앞에서 잡은 표기의 글자는 다시 쓰지 않는다. */
    private fun moneyTokens(line: String): List<Token> {
        val out = ArrayList<Token>()
        val used = BooleanArray(line.length)

        fun add(match: MatchResult, value: Long) {
            if (value <= 0L) return
            val s = match.range.first
            val e = match.range.last + 1
            for (i in s until e) if (used[i]) return
            for (i in s until e) used[i] = true
            out.add(Token(s, e, value, line.substring(s, e).trim()))
        }

        for (m in EOK.findAll(line)) {
            val eok = digits(m.groupValues[1])
            val man = m.groupValues.getOrNull(2)?.takeIf { it.isNotEmpty() }?.let { digits(it) } ?: 0L
            add(m, eok * 100_000_000L + man * 10_000L)
        }
        for (m in MAN.findAll(line)) add(m, digits(m.groupValues[1]) * 10_000L)
        for (m in WON.findAll(line)) add(m, digits(m.groupValues[1]))
        for (m in WON_PREFIX.findAll(line)) add(m, digits(m.groupValues[1]))
        for (m in BARE.findAll(line)) add(m, digits(m.groupValues[1]))
        for (m in PLAIN.findAll(line)) add(m, digits(m.groupValues[1]))

        return out.sortedBy { it.start }
    }

    /** 라벨이 붙은 글자만 있는 줄인지(값이 따로 있는 표 형태 판별용) */
    private fun looksLikeLabelOnly(line: String): Boolean {
        val letters = line.replace(Regex("""[\s:·•\-–—()\[\]{}<>|/\\,.~+]"""), "")
        return letters.isNotEmpty() && letters.none { it.isDigit() } && letters.length <= 20
    }

    private fun firstLabel(line: String, labels: List<String>, ignoreCase: Boolean = false): String? =
        labels.firstOrNull { line.contains(it, ignoreCase) }

    /** 한 줄(과 물려받은 라벨)로 점수를 매긴다. 라벨은 퇴직연금 > ISA > 총액 순으로 구체적인 것을 쓴다. */
    private fun scoreOf(
        line: String,
        context: String,
        token: Token,
        value: Long
    ): Hit {
        val pension = firstLabel(context, PENSION_LABELS, ignoreCase = true)
        val isa = firstLabel(context, ISA_LABELS, ignoreCase = true)
        val total = firstLabel(context, TOTAL_LABELS)
        val negative = firstLabel(context, NEGATIVE)

        var score = 0
        val label = when {
            pension != null -> { score += 80; pension }
            isa != null -> { score += 70; isa }
            total != null -> { score += 60; total }
            else -> ""
        }
        if (token.raw.contains(",")) score += 6
        if (line.contains("원") || line.contains("₩")) score += 5
        if (negative != null && label.isEmpty()) score -= 60
        score += when {
            value >= 1_000_000L -> 10
            value >= 100_000L -> 5
            value >= 10_000L -> 0
            else -> -25
        }
        return Hit(value, token.raw, label, line.trim(), score)
    }

    /** 캡처 전체 텍스트를 분석해 칸별 최선 후보를 고른다. */
    fun parse(text: String): Result {
        val lines = text.replace("\r", "\n")
            .split('\n')
            .map { it.replace('\u00A0', ' ').trim() }
            .filter { it.isNotEmpty() }

        val hits = ArrayList<Hit>()
        // 값이 라벨 아래 줄에 따로 있는 표 형태를 위해, 바로 위 라벨 줄을 최대 2개까지 물려준다.
        val labelBuffer = ArrayList<String>()
        for (line in lines) {
            val tokens = moneyTokens(line)
            if (tokens.isEmpty()) {
                if (looksLikeLabelOnly(line)) {
                    labelBuffer.add(line)
                    if (labelBuffer.size > 2) labelBuffer.removeAt(0)
                }
                continue
            }
            val context = (labelBuffer + line).joinToString(" ")
            for (t in tokens) hits.add(scoreOf(line, context, t, t.value))
            labelBuffer.clear()
        }

        fun bestFor(labels: List<String>): Hit? = hits
            .filter { h -> labels.any { h.label.contains(it, ignoreCase = true) } }
            .maxWithOrNull(compareBy({ it.score }, { it.value }))

        val pension = bestFor(PENSION_LABELS)
        val isa = bestFor(ISA_LABELS)
        val total = bestFor(TOTAL_LABELS) ?: hits
            .filter { it !== pension && it !== isa && it.label.isEmpty() && it.value >= 100_000L && it.score >= 0 }
            .maxWithOrNull(compareBy({ it.score }, { it.value }))

        val ranked = hits.sortedWith(compareByDescending<Hit> { it.score }.thenByDescending { it.value })
        return Result(total, pension, isa, ranked.take(8))
    }
}
