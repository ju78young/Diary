package com.nurungji.weeklydiary

import java.text.Normalizer

/**
 * OCR 로 읽은 한국어 금액 캡처에서 금액 후보를 골라 내는 파서 (v1.3.6 개선판).
 *
 * Android·ML Kit 에 의존하지 않는 순수 코틀린이라 JVM 단위 테스트로 그대로 검증한다.
 * (app/src/test/java/com/nurungji/weeklydiary/AmountParserTest.kt · AmountCaptureTest.kt)
 *
 * v1.3.6 에서 달라진 점 — 실제 제보 두 건(전체 캡처 · 윗줄만 자른 캡처)에서 나온 원인을 그대로 고쳤다.
 *  1. 쉼표 대신 점(.)·가운뎃점·따옴표로 읽히거나, `322, 101, 073` 처럼 쉼표 뒤에 공백이 끼거나,
 *     `322 101 073` 처럼 쉼표가 아예 사라진 경우도 **한 금액**으로 다시 붙여 읽는다.
 *     (예전에는 `322.101,073号` 에서 아무 값도 못 뽑아, 아래 수익금 줄만 총액으로 잡혔다)
 *  2. `원` 이 `월·워·옥·号` 로 잘못 읽혀도 금액으로 본다.
 *  3. 숫자 사이에서 `O·o → 0`, `l·I·|·! → 1` 로 잘못 읽힌 글자를 되살린다.
 *  4. `+32,560,408원 (25.41%)` 처럼 **부호(+)와 퍼센트가 붙은 손익·등락 줄은 총액 후보에서 뺀다**(flagged).
 *  5. 글자가 큰 줄(바운딩 박스 높이)과 여러 전처리 판(變형)에서 같은 값이 나온 줄에 점수를 더 준다 —
 *     캡처의 주인공인 큰 총액이 작은 손익 줄보다 앞선다.
 *  6. 자릿수 규칙(첫 덩어리 1~3자리 + 나머지 3자리씩, 또는 7~12자리)에 맞지 않는
 *     `25.41`(수익률) · `2026.11.30`(날짜) · `120주`(수량) 같은 숫자는 금액으로 쓰지 않는다.
 *
 * 다루는 표기
 *  - 12,340,000원 / 12340000원 / 12,340,000 원 / 322.101,073号 / 322 101 073 원
 *  - ₩12,340,000 / KRW 12,340,000
 *  - 1억 2,345만원 / 1억2,345만 / 3억원 / 45,000,000
 *  - 라벨이 값 위 줄에 따로 있는 표 형태(값만 있는 줄은 바로 윗줄 라벨을 물려받는다)
 *  - OCR 이 조각낸 한 줄: `322.` + `101,` + `073원` (레이아웃 병합 결과를 그대로 받는다)
 */
object AmountParser {

    /** 한 줄(또는 OCR 레이아웃이 병합한 한 행). [height] 는 글자 높이(px), [variant] 는 전처리 판 번호. */
    data class Row(val text: String, val height: Int = 0, val variant: Int = 0)

    /** 한 장의 캡처에서 읽은 모든 행과, 판별 원문(디버깅·지원 수 계산용). */
    data class Page(val rows: List<Row>, val texts: List<String> = emptyList())

    /** 금액 후보 하나. label 은 그 줄(또는 물려받은 윗줄)에서 찾은 항목 이름이다. */
    data class Hit(
        val value: Long,
        val raw: String,
        val label: String,
        val line: String,
        val score: Int,
        val support: Int = 1,
        val variant: Int = 0,
        /** 손익·등락 줄(부호 + 또는 % 붙음) — 총액 후보에서 뺀다 */
        val flagged: Boolean = false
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
        "순자산", "총잔고", "예수금", "잔고", "총액", "합계", "평가 금액", "잔액"
    )
    private val PENSION_LABELS = listOf(
        "퇴직연금", "개인형IRP", "IRP", "연금저축", "DC형", "DB형", "퇴직연금DC", "퇴직연금DB"
    )
    private val ISA_LABELS = listOf("ISA", "중개형ISA", "중개형 ISA")

    /** 금액은 맞지만 계좌 잔액이 아닌 숫자(손익·수익률·거래 금액) */
    private val NEGATIVE = listOf(
        "수익률", "평가손익", "평가손실", "평가이익", "수익금", "이익금", "손실", "이익",
        "매입", "매도", "주문", "체결", "출금", "입금", "이자", "세금", "수수료",
        "전일대비", "전일 대비", "대비", "변동", "등락", "배당", "원천징수", "한도", "신용",
        "계좌번호", "계좌 번호", "수량", "단가", "기준가"
    )

    /** 부호 — 이 글자가 금액 바로 앞에 붙어 있으면 손익·등락 줄이다 */
    private val SIGN_CHARS = setOf('+', '-', '−', '–', '▲', '▼', '△', '▽', '↑', '↓')

    /* ---------- 숫자 표기 ---------- */

    private val EOK = Regex("""(\d{1,3})\s*억(?:\s*(\d{1,4}(?:,\d{3})*)\s*만?)?""")
    private val MAN = Regex("""(\d{1,3}(?:,\d{3})+|\d{1,6})\s*만\s*원?""")

    /** OCR 이 자주 바꿔 읽는 숫자 글자 — 숫자 덩어리 안에서만 되살린다 */
    private val CONFUSABLE = mapOf(
        'O' to '0', 'o' to '0', 'D' to '0', 'Q' to '0',
        'I' to '1', 'l' to '1', '|' to '1', '!' to '1', 'i' to '1'
    )

    /** 숫자 덩어리 안에서 자릿수 구분으로 볼 수 있는 글자 (OCR 은 쉼표를 점·가운뎃점·따옴표로도 읽는다) */
    private val SEPARATORS = setOf(',', '.', '·', '•', '\'', '’', '`')

    /** 원 단위로 볼 수 있는 글자 — `원` 이 `월·워·옥·号` 로 읽히는 경우가 흔하다 */
    private val WON_UNITS = setOf('원', '월', '워', '윈', '옥', '号', '元', '圜', 'W', 'w')

    private fun digits(s: String): Long = s.replace(",", "").replace(" ", "").toLongOrNull() ?: 0L

    private class Token(
        val start: Int,
        val end: Int,
        val value: Long,
        val raw: String,
        val hasUnit: Boolean,
        val grouped: Boolean
    )

    /** 한 단어(공백으로 나뉜 덩어리) */
    private class Word(val start: Int, val end: Int, val text: String)

    private fun words(line: String): List<Word> {
        val out = ArrayList<Word>()
        var i = 0
        while (i < line.length) {
            if (line[i].isWhitespace()) { i++; continue }
            val s = i
            while (i < line.length && !line[i].isWhitespace()) i++
            out.add(Word(s, i, line.substring(s, i)))
        }
        return out
    }

    private fun isDigitish(c: Char): Boolean = c.isDigit() || CONFUSABLE.containsKey(c)

    private fun digitOf(c: Char): Char = if (c.isDigit()) c else CONFUSABLE[c] ?: c

    /** 글자 하나가 숫자 덩어리에 들어갈 수 있는가 (숫자·혼동 글자·자릿수 구분·원 단위) */
    private fun isAmountish(c: Char): Boolean = isDigitish(c) || c in SEPARATORS || c in WON_UNITS || c == '(' || c == ')'

    /** 자릿수 덩어리 검사 — 첫 덩어리 1~3자리 + 나머지는 정확히 3자리 */
    private fun valueOfGroups(groups: List<String>): Long? {
        if (groups.isEmpty()) return null
        if (groups.size == 1) {
            val g = groups[0]
            return when {
                g.length in 7..12 -> g.toLongOrNull()
                g.length in 4..6 -> g.toLongOrNull()      // 8,500 같은 소액 (점수에서 크게 깎인다)
                else -> null
            }
        }
        if (groups[0].length !in 1..3) return null
        for (g in groups.drop(1)) if (g.length != 3) return null
        if (groups.sumOf { it.length } !in 4..12) return null
        return groups.joinToString("").toLongOrNull()
    }

    /**
     * 한 단어에서 금액을 뽑는다. 그 단어에 숫자 말고 다른 글자가 섞여 있으면(라벨 등) null.
     * 반환값의 value 가 null 이면 "숫자만 있는 조각"이라는 뜻이다 (앞뒤 조각과 붙여 볼 후보).
     */
    private fun parseWordNumber(w: Word, line: String): NumPiece? {
        var s = 0
        var e = w.text.length
        // 앞뒤의 괄호·단위·따옴표는 숫자 밖으로 본다
        while (s < e && (w.text[s] == '(' || w.text[s] == '[' || w.text[s] == ':')) s++
        while (e > s && (w.text[e - 1] == ')' || w.text[e - 1] == ']' || w.text[e - 1] == '(')) e--
        var hasUnit = false
        while (e > s && w.text[e - 1] in WON_UNITS) { hasUnit = true; e-- }
        var prefixUnit = false
        while (s < e && w.text[s] in WON_UNITS) { prefixUnit = true; s++ }
        if (s >= e) return null
        val core = w.text.substring(s, e)
        if (core.isEmpty()) return null
        // 숫자·구분자 말고 다른 글자가 있으면 숫자 덩어리가 아니다
        for (c in core) if (!isDigitish(c) && c !in SEPARATORS) return null
        if (core.none { isDigitish(it) }) return null

        val groups = ArrayList<String>()
        val cur = StringBuilder()
        for (c in core) {
            if (isDigitish(c)) cur.append(digitOf(c))
            else if (cur.isNotEmpty()) { groups.add(cur.toString()); cur.setLength(0) }
        }
        if (cur.isNotEmpty()) groups.add(cur.toString())
        if (groups.isEmpty()) return null
        val value = valueOfGroups(groups)
        val grouped = groups.size > 1
        return NumPiece(
            start = w.start + s,
            end = w.start + e,
            digits = groups.joinToString(""),
            value = value,
            raw = line.substring(w.start, w.end).trim(),
            hasUnit = hasUnit || prefixUnit,
            grouped = grouped
        )
    }

    /** 한 단어에서 뽑은 숫자 조각 */
    private class NumPiece(
        val start: Int,
        val end: Int,
        val digits: String,
        val value: Long?,
        val raw: String,
        val hasUnit: Boolean,
        val grouped: Boolean
    )

    /** 한 줄에서 금액 토큰을 뽑는다. 앞에서 잡은 표기의 글자는 다시 쓰지 않는다. */
    private fun moneyTokens(line: String): List<Token> {
        val out = ArrayList<Token>()
        val used = BooleanArray(line.length)

        fun add(start: Int, end: Int, value: Long, hasUnit: Boolean, grouped: Boolean) {
            if (value <= 0L) return
            for (i in start until end) if (used[i]) return
            for (i in start until end) used[i] = true
            out.add(Token(start, end, value, line.substring(start, end).trim(), hasUnit, grouped))
        }

        // 1) 억·만 표기 — 이게 잡히면 그 글자는 아래 단어 스캔에서 건너뛴다
        for (m in EOK.findAll(line)) {
            val eok = digits(m.groupValues[1])
            val man = m.groupValues.getOrNull(2)?.takeIf { it.isNotEmpty() }?.let { digits(it) } ?: 0L
            add(m.range.first, m.range.last + 1, eok * 100_000_000L + man * 10_000L, true, true)
        }
        for (m in MAN.findAll(line)) add(m.range.first, m.range.last + 1, digits(m.groupValues[1]) * 10_000L, true, true)

        // 2) 단어 단위 스캔 — 잘린 캡처·조각난 인식(`322.` `101,` `073원`)을 붙여 읽는다
        //    (억·만으로 이미 잡은 글자가 걸친 단어는 건너뛴다 — `073원` 만 따로 잡는 일이 없도록)
        val ws = words(line).filter { w -> (w.start until w.end).none { used[it] } }
        val pieces = ws.map { parseWordNumber(it, line) }

        // 2-1) 한 단어 안에서 완성된 금액
        for (p in pieces) {
            if (p == null || p.value == null) continue
            add(p.start, p.end, p.value, p.hasUnit, p.grouped)
        }

        // 2-2) 숫자만 있는 조각이 이어지면(`322` `101` `073원`) 하나의 금액으로 붙인다
        var i = 0
        while (i < pieces.size) {
            if (pieces[i] == null || pieces[i]!!.value != null) { i++; continue }
            var j = i
            val joined = StringBuilder()
            while (j < pieces.size) {
                val p = pieces[j] ?: break
                if (p.value != null) break
                // 자릿수가 3자리가 아니면(예: `12` `34`) 붙이지 않는다
                if (p.digits.length != 3 && !(j == i && p.digits.length in 1..3)) break
                joined.append(p.digits)
                if (joined.length > 12) break
                if (p.hasUnit) { j++; break }
                j++
            }
            val last = if (j > i) pieces[j - 1] else null
            if (j - i >= 2 && last != null && joined.length in 7..12) {
                val value = joined.toString().toLongOrNull()
                if (value != null && value > 0) {
                    add(pieces[i]!!.start, last.end, value, last.hasUnit, true)
                }
            }
            i = if (j > i) j else i + 1
        }

        return out.sortedBy { it.start }
    }

    /** 라벨이 붙은 글자만 있는 줄인지(값이 따로 있는 표 형태 판별용) */
    private fun looksLikeLabelOnly(line: String): Boolean {
        val letters = line.replace(Regex("""[\s:·•\-–—()\[\]{}<>|/\\,.~+]"""), "")
        return letters.isNotEmpty() && letters.none { it.isDigit() } && letters.length <= 20
    }

    private fun firstLabel(line: String, labels: List<String>, ignoreCase: Boolean = false): String? =
        labels.firstOrNull { line.contains(it, ignoreCase) }

    /** 글자 안에서 항목 이름이 나오는 위치 (같은 이름이 여러 번이면 모두) */
    private class LabelAt(val name: String, val start: Int, val rank: Int)   // rank 0=퇴직연금, 1=ISA

    private fun labelsAt(text: String): List<LabelAt> {
        val out = ArrayList<LabelAt>()
        for ((rank, list) in listOf(PENSION_LABELS, ISA_LABELS).withIndex()) {
            for (label in list) {
                var i = text.indexOf(label, 0, true)
                while (i >= 0) {
                    out.add(LabelAt(label, i, rank))
                    i = text.indexOf(label, i + 1, true)
                }
            }
        }
        return out.sortedBy { it.start }
    }

    /**
     * 한 행에 항목 이름이 **여러 개** 섮여 있으면(예: 두 칸짜리 표가 한 줄로 합쳐진 경우)
     * 금액 바로 왼쪽에 가장 가까운 이름을 그 금액의 항목으로 본다.
     * 이름이 하나뿐이거나 없으면 예전처럼 문장 전체의 이름을 물려준다.
     */
    private fun labelForToken(context: String, line: String, tokenStart: Int): Pair<String?, Int> {
        val at = labelsAt(context)
        val names = at.map { it.name }.distinct()
        if (names.size <= 1) {
            val one = at.lastOrNull() ?: return null to 0
            return one.name to (if (one.rank == 0) 1 else 2)
        }
        // 이 행에서 금액 왼쪽에 있는 이름 중 가장 가까운 것 (없으면 오른쪽에서 가장 가까운 것)
        val lineStart = context.length - line.length       // 이 행이 context 에서 시작하는 위치
        val pos = lineStart + tokenStart
        val left = at.filter { it.start <= pos }.maxByOrNull { it.start }
        val pick = left ?: at.filter { it.start >= pos }.minByOrNull { it.start } ?: at.first()
        // 너무 멀리 있는 이름은 이 금액의 이름이 아니라고 본다(행 높이 감안 없이 글자 수로만)
        if (kotlin.math.abs(pick.start - pos) > 60) return null to 0
        return pick.name to (if (pick.rank == 0) 1 else 2)
    }

    /** 금액 바로 앞에 부호(+/-/▲/▼)가 붙었는가 — 손익·등락 줄 표시 */
    private fun hasSignBefore(line: String, start: Int): Boolean {
        var i = start - 1
        while (i >= 0 && (line[i] == ' ' || line[i] == '\t')) i--
        return i >= 0 && line[i] in SIGN_CHARS
    }

    /** 괄호 퍼센트 `(25.41%)` 나 `%` 가 같은 줄에 있는가 — 손익률 줄 표시 */
    private fun hasPercent(line: String): Boolean = line.contains('%') || line.contains('％')

    /**
     * 한 줄(과 물려받은 라벨)로 점수를 매긴다.
     *  라벨은 퇴직연금 > ISA > 총액 순으로 구체적인 것을 쓰고,
     *  손익·등락 줄(부호·%)은 [Hit.flagged] 로 표시해 총액 후보에서 뺀다.
     */
    private fun scoreOf(row: Row, line: String, context: String, token: Token, maxHeight: Int): Hit {
        val pension = firstLabel(context, PENSION_LABELS, ignoreCase = true)
        val isa = firstLabel(context, ISA_LABELS, ignoreCase = true)
        val total = firstLabel(context, TOTAL_LABELS)
        val negative = firstLabel(context, NEGATIVE)
        // 항목 이름이 여러 개인 행에서는 금액 바로 옆의 이름을 그 금액 것으로 본다
        val (nearLabel, nearRank) = labelForToken(context, line, token.start)

        var score = 0
        val label = when {
            nearRank == 1 -> { score += 80; nearLabel ?: pension ?: "" }
            nearRank == 2 -> { score += 70; nearLabel ?: isa ?: "" }
            pension != null -> { score += 80; pension }
            isa != null -> { score += 70; isa }
            total != null -> { score += 60; total }
            else -> ""
        }
        if (token.grouped) score += 6
        if (token.hasUnit || line.contains("원") || line.contains("₩")) score += 8
        if (negative != null && label.isEmpty()) score -= 60
        score += when {
            token.value >= 1_000_000L -> 10
            token.value >= 100_000L -> 5
            token.value >= 10_000L -> 0
            else -> -25
        }
        // 글자가 큰 줄 = 그 화면의 주인공(총액)일 가능성이 높다
        if (row.height > 0 && maxHeight > 0) {
            score += (24 * row.height / maxHeight)
        }
        // 부호·퍼센트가 붙은 손익·등락 줄은 총액 후보에서 뺀다
        val flagged = hasSignBefore(line, token.start) || hasPercent(line)
        if (hasSignBefore(line, token.start)) score -= 45
        if (hasPercent(line)) score -= 45

        return Hit(
            value = token.value,
            raw = token.raw,
            label = label,
            line = line.trim(),
            score = score,
            variant = row.variant,
            flagged = flagged
        )
    }

    /** 캡처 전체 텍스트를 분석해 칸별 최선 후보를 고른다. */
    fun parse(text: String): Result = parse(
        Page(text.replace("\r", "\n").split('\n').map { Row(it.replace('\u00A0', ' ').trim()) })
    )

    /** 레이아웃(바운딩 박스)까지 반영해 분석한다. */
    fun parse(page: Page): Result {
        val rows = page.rows
            .map { Row(normalizeText(it.text).trim(), it.height, it.variant) }
            .filter { it.text.isNotEmpty() }
        val maxHeight = rows.maxOfOrNull { it.height } ?: 0

        val hits = ArrayList<Hit>()
        // 값이 라벨 아래 줄에 따로 있는 표 형태를 위해, 바로 위 라벨 줄을 최대 2개까지 물려준다.
        val labelBuffer = ArrayList<String>()
        for (row in rows) {
            val line = row.text
            val tokens = moneyTokens(line)
            if (tokens.isEmpty()) {
                if (looksLikeLabelOnly(line)) {
                    labelBuffer.add(line)
                    if (labelBuffer.size > 2) labelBuffer.removeAt(0)
                }
                continue
            }
            val context = (labelBuffer + line).joinToString(" ")
            for (t in tokens) hits.add(scoreOf(row, line, context, t, maxHeight))
            labelBuffer.clear()
        }

        // 전처리 판(變형)에서 같은 값이 여러 번 나왔으면 그만큼 믿는다
        val supportByValue = hits.groupBy { it.value }.mapValues { e -> e.value.map { it.variant }.toSet().size }
        val scored = hits.map { h ->
            val support = supportByValue[h.value] ?: 1
            h.copy(support = support, score = h.score + (support - 1) * 8)
        }

        fun bestFor(labels: List<String>): Hit? = scored
            .filter { h -> labels.any { h.label.contains(it, ignoreCase = true) } }
            .maxWithOrNull(compareBy({ it.score }, { it.value }))

        val pension = bestFor(PENSION_LABELS)
        val isa = bestFor(ISA_LABELS)
        val total = bestFor(TOTAL_LABELS) ?: scored
            .filter {
                it.value >= 100_000L && it.score >= 0 && !it.flagged &&
                    it.label.isEmpty()
            }
            .maxWithOrNull(compareBy({ it.score }, { it.value }))

        val ranked = scored.sortedWith(compareByDescending<Hit> { it.score }.thenByDescending { it.value })
        return Result(total, pension, isa, ranked.take(8))
    }

    /* ---------- 글자 정리 ---------- */

    /**
     * OCR 원문을 비교적 순한 형태로 바꾼다.
     *  - 전각 숫자·전각 쉼표 등은 NFKC 로 반각으로
     *  - 원 기호(￦)·중점 따옴표 등 구분자를 표준형으로
     */
    fun normalizeText(raw: String): String {
        var s = try {
            Normalizer.normalize(raw, Normalizer.Form.NFKC)
        } catch (t: Throwable) {
            raw
        }
        s = s.replace('\u00A0', ' ')
            .replace('，', ',')
            .replace('٫', ',')
            .replace('・', '·')
            .replace('’', '\'')
            .replace('＇', '\'')
            .replace('￦', '₩')
        return s
    }
}
