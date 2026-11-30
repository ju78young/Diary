package com.nurungji.weeklydiary

/**
 * ML Kit 이 준 글자 조각(엘리먼트)과 바운딩 박스를 **화면에 보이는 한 줄(행)** 로 다시 합친다. (v1.3.6)
 *
 * 왜 필요한가 — 계좌 캡처를 꽉 자르면 ML Kit 이 `322,` `101,` `073원` 처럼 숫자를 여러 조각으로
 * 나눠 돌려준다. 예전에는 이 조각들을 각각 다른 줄로 다뤄 `322` · `101,073` 같은 반쪽 금액만
 * 후보가 됐다. 박스 위치로 같은 행인 조각을 이어 붙이면 원래 숫자 하나로 되살아난다.
 *
 * Android 의존이 없는 순수 코틀린이라 JVM 단위 테스트로 그대로 검증한다.
 * (app/src/test/java/com/nurungji/weeklydiary/OcrLayoutTest.kt)
 */
object OcrLayout {

    /** OCR 이 준 글자 조각 하나 — 화면 좌표(px) */
    data class Item(
        val text: String,
        val left: Int,
        val top: Int,
        val right: Int,
        val bottom: Int
    ) {
        val height: Int get() = (bottom - top).coerceAtLeast(0)
        val cy: Float get() = (top + bottom) / 2f
    }

    /** 한 행으로 합친 결과 */
    data class Row(
        val text: String,
        val height: Int,
        val left: Int,
        val top: Int,
        val right: Int,
        val bottom: Int
    )

    /** 세로로 겹치는 비율이 이보다 크면 같은 행으로 본다 */
    private const val SAME_ROW = 0.5f

    /** 이 정도(행 높이 대비)보다 벌어지면 띄어쓰기로 잇는다 */
    private const val GAP_RATIO = 0.30f

    /** 조각들을 화면에 보이는 순서(위→아래, 왼쪽→오른쪽)의 행으로 합친다. */
    fun rows(items: List<Item>): List<Row> {
        val list = items.filter { it.text.isNotBlank() }.sortedBy { it.cy }
        if (list.isEmpty()) return emptyList()

        val groups = ArrayList<MutableList<Item>>()
        val boxes = ArrayList<IntArray>()      // left, top, right, bottom

        for (item in list) {
            var best = -1
            var bestOverlap = 0f
            for (i in groups.indices) {
                val b = boxes[i]
                val overlap = minOf(item.bottom, b[3]) - maxOf(item.top, b[1])
                if (overlap <= 0) continue
                val shorter = minOf(item.height.coerceAtLeast(1), (b[3] - b[1]).coerceAtLeast(1))
                val ratio = overlap.toFloat() / shorter
                if (ratio >= SAME_ROW && ratio > bestOverlap) {
                    bestOverlap = ratio
                    best = i
                }
            }
            if (best >= 0) {
                groups[best].add(item)
                val b = boxes[best]
                b[0] = minOf(b[0], item.left)
                b[1] = minOf(b[1], item.top)
                b[2] = maxOf(b[2], item.right)
                b[3] = maxOf(b[3], item.bottom)
            } else {
                groups.add(mutableListOf(item))
                boxes.add(intArrayOf(item.left, item.top, item.right, item.bottom))
            }
        }

        val out = ArrayList<Row>(groups.size)
        for (index in groups.indices) {
            val g = groups[index]
            val sorted = g.sortedBy { it.left }
            val height = sorted.maxOf { it.height }
            val sb = StringBuilder()
            var prevRight = Int.MIN_VALUE
            for (item in sorted) {
                if (prevRight != Int.MIN_VALUE) {
                    val gap = item.left - prevRight
                    if (gap > (GAP_RATIO * height.coerceAtLeast(1))) sb.append(' ')
                }
                sb.append(item.text)
                prevRight = maxOf(prevRight, item.right)
            }
            val b = boxes[index]
            out.add(Row(sb.toString(), height, b[0], b[1], b[2], b[3]))
        }
        // 위→아래 순서
        out.sortWith(compareBy({ it.top }, { it.left }))
        return out
    }
}
