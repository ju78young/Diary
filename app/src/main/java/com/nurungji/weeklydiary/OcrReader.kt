package com.nurungji.weeklydiary

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.Paint
import android.media.ExifInterface
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.text.Text
import com.google.mlkit.vision.text.TextRecognition
import com.google.mlkit.vision.text.TextRecognizer
import com.google.mlkit.vision.text.korean.KoreanTextRecognizerOptions
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/**
 * 앱 안에서 도는 한국어 OCR (Google ML Kit, 모델 내장 → 인터넷 없이 동작).
 *
 * 계좌 캡처 사진을 인식해 글자를 뽑고, [AmountParser] 로 금액 후보를 골라
 * 웹 화면(JS)에 JSON 으로 돌려준다. 사진 자체는 기기 밖으로 나가지 않는다.
 *
 * v1.3.6 — 실제 제보 두 장으로 확인한 실패를 이렇게 고쳤다.
 *  1. **여백 패딩·확대** — 글자가 사진 가장자리에 닿을 만큼 꽉 자른 캡처는 ML Kit 이 앞뒤 글자를
 *     놓치거나 조각으로 쪼갠다. 인식 전에 [OcrPrep] 계획대로 사방 흰 여백을 넣고, 작으면 키운다.
 *  2. **두 판(變形) 비교** — 원본 판과 흑백 이진화 판을 모두 읽어, 두 판에서 같은 금액이 나오면
 *     그 값을 더 믿는다(지원 수). 한 판에서만 튀는 잘못된 숫자를 눌러 준다.
 *  3. **레이아웃 병합** — ML Kit 이 `128,` `340,` `912원` 처럼 쪼갠 조각을 바운딩 박스로
 *     한 행으로 합쳐([OcrLayout]) 원래 숫자로 되살린다. 글자 높이도 함께 넘겨,
 *     큼직한 총액이 작은 손익 줄보다 앞서게 한다.
 */
class OcrReader(private val context: Context) {

    private val recognizer: TextRecognizer by lazy {
        TextRecognition.getClient(KoreanTextRecognizerOptions.Builder().build())
    }

    /** 한 판(變形)의 인식 결과 */
    private class Pass(val variant: Int, val text: Text)

    fun recognize(file: File, done: (JSONObject) -> Unit) {
        if (!file.exists() || file.length() == 0L) {
            done(error("이미지 파일을 읽을 수 없습니다"))
            return
        }
        val base = try {
            decode(file)
        } catch (t: Throwable) {
            null
        }
        if (base == null) {
            done(error("이미지를 열 수 없습니다"))
            return
        }

        val plan = OcrPrep.plan(base.width, base.height)
        val variants = ArrayList<Pair<Int, Bitmap>>()
        try {
            variants.add(0 to render(base, plan, binarize = false))
            // 아주 큰 캡처는 한 판만 본다(메모리·시간) — 보통 캡처는 두 판을 비교한다
            if (base.width.toLong() * base.height <= 12_000_000L) {
                variants.add(1 to render(base, plan, binarize = true))
            }
        } catch (t: Throwable) {
            // 메모리 부족 등 — 원본 그대로라도 한 번 읽어 본다
            variants.clear()
        } finally {
            base.recycle()
        }
        if (variants.isEmpty()) {
            val fallback = InputImage.fromFilePath(context, android.net.Uri.fromFile(file))
            processAsync(fallback, 0, emptyList(), done)
            return
        }

        runPasses(variants, 0, ArrayList(), done)
    }

    /** 판을 차례로 읽는다 — ML Kit 콜백이 오면 다음 판으로 넘어간다. */
    private fun runPasses(
        variants: List<Pair<Int, Bitmap>>,
        index: Int,
        passes: ArrayList<Pass>,
        done: (JSONObject) -> Unit
    ) {
        if (index >= variants.size) {
            variants.forEach { (_, b) -> if (!b.isRecycled) b.recycle() }
            done(result(passes))
            return
        }
        val (variant, bitmap) = variants[index]
        val image = try {
            InputImage.fromBitmap(bitmap, 0)
        } catch (t: Throwable) {
            runPasses(variants, index + 1, passes, done)
            return
        }
        try {
            recognizer.process(image)
                .addOnSuccessListener { text ->
                    passes.add(Pass(variant, text))
                    runPasses(variants, index + 1, passes, done)
                }
                .addOnFailureListener {
                    runPasses(variants, index + 1, passes, done)
                }
        } catch (t: Throwable) {
            runPasses(variants, index + 1, passes, done)
        }
    }

    private fun processAsync(image: InputImage, variant: Int, passes: List<Pass>, done: (JSONObject) -> Unit) {
        try {
            recognizer.process(image)
                .addOnSuccessListener { text -> done(result(passes + Pass(variant, text))) }
                .addOnFailureListener { e -> done(error(e.message ?: "글자를 읽지 못했습니다")) }
        } catch (t: Throwable) {
            done(error(t.message ?: "글자를 읽지 못했습니다"))
        }
    }

    /* ---------------- 이미지 준비 ---------------- */

    private fun decode(file: File): Bitmap? {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(file.absolutePath, bounds)
        val w = bounds.outWidth
        val h = bounds.outHeight
        if (w <= 0 || h <= 0) return null

        var sample = 1
        while (maxOf(w, h) / sample > OcrPrep.MAX_SIDE) sample *= 2
        val opts = BitmapFactory.Options().apply {
            inSampleSize = sample
            inPreferredConfig = Bitmap.Config.ARGB_8888
        }
        val bitmap = BitmapFactory.decodeFile(file.absolutePath, opts) ?: return null
        val orientation = try {
            ExifInterface(file.absolutePath)
                .getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL)
        } catch (t: Throwable) {
            ExifInterface.ORIENTATION_NORMAL
        }
        val matrix = PhotoPrep.orientationMatrix(orientation)
        return try {
            val turned = Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, matrix, true)
            if (turned !== bitmap) bitmap.recycle()
            turned
        } catch (t: Throwable) {
            bitmap
        }
    }

    /** 여백을 넣고(작으면 키워서) 한 장의 인식용 비트맵을 만든다. */
    private fun render(src: Bitmap, plan: OcrPrep.Plan, binarize: Boolean): Bitmap {
        val out = Bitmap.createBitmap(plan.outW, plan.outH, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(out)
        canvas.drawColor(Color.WHITE)
        val matrix = Matrix().apply {
            postScale(plan.scale, plan.scale)
            postTranslate(plan.padX.toFloat(), plan.padY.toFloat())
        }
        canvas.drawBitmap(src, matrix, Paint(Paint.FILTER_BITMAP_FLAG or Paint.ANTI_ALIAS_FLAG))
        if (binarize) binarizeInPlace(out)
        return out
    }

    /** 흑백 이진화(오츠 임계값) — 회색 배경·얇은 글씨에서 대비를 세운다. */
    private fun binarizeInPlace(bitmap: Bitmap) {
        val w = bitmap.width
        val h = bitmap.height
        if (w <= 0 || h <= 0) return
        val px = IntArray(w * h)
        bitmap.getPixels(px, 0, w, 0, 0, w, h)
        val grey = IntArray(w * h)
        val hist = IntArray(256)
        for (i in px.indices) {
            val p = px[i]
            val g = (((p shr 16 and 0xFF) * 299 + (p shr 8 and 0xFF) * 587 + (p and 0xFF) * 114) / 1000)
            grey[i] = g
            hist[g]++
        }
        val total = grey.size
        var sum = 0.0
        for (t in 0..255) sum += t.toDouble() * hist[t]
        var sumB = 0.0
        var wB = 0
        var maxVar = -1.0
        var threshold = 128
        for (t in 0..255) {
            wB += hist[t]
            if (wB == 0) continue
            val wF = total - wB
            if (wF == 0) break
            sumB += t.toDouble() * hist[t]
            val mB = sumB / wB
            val mF = (sum - sumB) / wF
            val between = wB.toDouble() * wF * (mB - mF) * (mB - mF)
            if (between > maxVar) {
                maxVar = between
                threshold = t
            }
        }
        for (i in px.indices) {
            px[i] = if (grey[i] <= threshold) Color.BLACK else Color.WHITE
        }
        bitmap.setPixels(px, 0, w, 0, 0, w, h)
    }

    /* ---------------- 결과 ---------------- */

    private fun error(message: String): JSONObject =
        JSONObject().put("ok", false).put("error", message)

    /** ML Kit 결과를 행 단위로 합쳐 [AmountParser.Row] 로 바꾼다. */
    private fun rowsOf(text: Text, variant: Int): List<AmountParser.Row> {
        val items = ArrayList<OcrLayout.Item>()
        val lines = ArrayList<OcrLayout.Item>()
        for (block in text.textBlocks) {
            for (line in block.lines) {
                val b = line.boundingBox
                if (b != null) lines.add(OcrLayout.Item(line.text, b.left, b.top, b.right, b.bottom))
                val elements = line.elements
                if (elements.isEmpty()) {
                    if (b != null) items.add(OcrLayout.Item(line.text, b.left, b.top, b.right, b.bottom))
                    continue
                }
                for (el in elements) {
                    val eb = el.boundingBox ?: continue
                    items.add(OcrLayout.Item(el.text, eb.left, eb.top, eb.right, eb.bottom))
                }
            }
        }
        // 조각(엘리먼트)을 위치로 이어 붙인 행 + ML Kit 이 끊어 준 원래 줄을 함께 넘긴다.
        // 같은 판(variant) 안의 중복은 지원 수에 영향을 주지 않고, 한쪽이 놓친 금액을 다른 쪽이 잡는다.
        val out = ArrayList<AmountParser.Row>()
        OcrLayout.rows(items).forEach { out.add(AmountParser.Row(it.text, it.height, variant)) }
        OcrLayout.rows(lines).forEach { out.add(AmountParser.Row(it.text, it.height, variant)) }
        return out
    }

    private fun result(passes: List<Pass>): JSONObject {
        val rows = ArrayList<AmountParser.Row>()
        val texts = ArrayList<String>()
        for (p in passes) {
            rows.addAll(rowsOf(p.text, p.variant))
            if (p.text.text.isNotBlank()) texts.add(p.text.text)
        }
        val parsed = AmountParser.parse(AmountParser.Page(rows, texts))
        fun hit(h: AmountParser.Hit?): Any = if (h == null) JSONObject.NULL else JSONObject()
            .put("value", h.value)
            .put("raw", h.raw)
            .put("label", h.label)
            .put("score", h.score)
            .put("support", h.support)
            .put("flagged", h.flagged)

        val candidates = JSONArray()
        parsed.all.forEach { candidates.put(hit(it)) }

        val mainText = texts.firstOrNull() ?: ""
        return JSONObject()
            .put("ok", true)
            .put("text", mainText.take(4000))
            .put("chars", mainText.length)
            .put("rows", rows.size)
            .put("variants", passes.size)
            .put("total", hit(parsed.total))
            .put("pension", hit(parsed.pension))
            .put("isa", hit(parsed.isa))
            .put("candidates", candidates)
    }

    fun close() {
        try {
            recognizer.close()
        } catch (t: Throwable) {
            // 이미 닫힘
        }
    }
}
