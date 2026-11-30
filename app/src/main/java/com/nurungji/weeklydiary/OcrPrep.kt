package com.nurungji.weeklydiary

/**
 * 계좌 캡처 OCR 전처리 계산 (v1.3.6).
 *
 * 제보 사진(`128,340,912원` 한 줄, 2048×335)은 **글자가 위아래 끝에 닿을 만큼 꽉 잘린** 캡처였다.
 * ML Kit 은 글자가 사진 가장자리에 붙어 있으면 앞뒤 글자를 놓치거나 여러 조각으로 쪼개 읽는다.
 * 그래서 인식 전에
 *  - 글자 높이가 작으면(짧은 변 < 240px) 키워서 넣고(최대 3배),
 *  - 사방에 흰 여백을 넣어(사진 높이의 15%, 최소 32px) 글자가 가장자리에 닿지 않게 한다.
 *
 * 계산만 담당하는 순수 코틀린이라 JVM 단위 테스트로 검증한다. (OcrPrepTest.kt)
 */
object OcrPrep {

    /** 이보다 짧은 변이 작으면 확대한다 — 글자 높이가 8~12px 밑으로 내려가면 인식률이 뚝 떨어진다 */
    const val MIN_SHORT_SIDE = 240

    /** 확대 상한 */
    const val MAX_SCALE = 3.0f

    /** 사방 여백 — 사진 높이 대비 */
    const val PAD_RATIO = 0.15f

    /** 사방 여백 최소(px) */
    const val MIN_PAD = 32

    /** 전처리 후 한 변 상한 — 이보다 커지면 ML Kit 입력으로 과하다 */
    const val MAX_SIDE = 4096

    /** 확대 배율·크기·여백 계산 결과 */
    data class Plan(
        val scale: Float,
        val scaledW: Int,
        val scaledH: Int,
        val padX: Int,
        val padY: Int
    ) {
        val outW: Int get() = scaledW + padX * 2
        val outH: Int get() = scaledH + padY * 2
    }

    fun plan(w: Int, h: Int): Plan {
        if (w <= 0 || h <= 0) return Plan(1f, 1, 1, MIN_PAD, MIN_PAD)
        val short = minOf(w, h)
        var scale = if (short < MIN_SHORT_SIDE) {
            (MIN_SHORT_SIDE.toFloat() / short).coerceAtMost(MAX_SCALE)
        } else 1f

        fun build(s: Float): Plan {
            val sw = (w * s).toInt().coerceAtLeast(1)
            val sh = (h * s).toInt().coerceAtLeast(1)
            val pad = maxOf(MIN_PAD, (sh * PAD_RATIO).toInt())
            return Plan(s, sw, sh, pad, pad)
        }

        var p = build(scale)
        // 너무 커지면(아주 긴 캡처를 3배로 키운 경우) 배율을 낮춰 한 변 상한 안에 넣는다
        while (p.outW > MAX_SIDE && scale > 0.2f) {
            scale *= 0.8f
            p = build(scale)
        }
        return p
    }

    /** 원본 → 전처리본 좌표 변환에 쓰는 값 (검사용) */
    fun isPadded(plan: Plan): Boolean = plan.padX > 0 || plan.padY > 0
}
