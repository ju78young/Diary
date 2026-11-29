package com.nurungji.weeklydiary

import android.content.Context
import android.net.Uri
import com.google.mlkit.vision.common.InputImage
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
 */
class OcrReader(private val context: Context) {

    private val recognizer: TextRecognizer by lazy {
        TextRecognition.getClient(KoreanTextRecognizerOptions.Builder().build())
    }

    fun recognize(file: File, done: (JSONObject) -> Unit) {
        if (!file.exists() || file.length() == 0L) {
            done(error("이미지 파일을 읽을 수 없습니다"))
            return
        }
        val image = try {
            InputImage.fromFilePath(context, Uri.fromFile(file))
        } catch (t: Throwable) {
            done(error("이미지를 열 수 없습니다: ${t.message}"))
            return
        }
        try {
            recognizer.process(image)
                .addOnSuccessListener { text -> done(result(text.text)) }
                .addOnFailureListener { e -> done(error(e.message ?: "글자를 읽지 못했습니다")) }
        } catch (t: Throwable) {
            done(error(t.message ?: "글자를 읽지 못했습니다"))
        }
    }

    private fun error(message: String): JSONObject =
        JSONObject().put("ok", false).put("error", message)

    private fun result(text: String): JSONObject {
        val parsed = AmountParser.parse(text)
        fun hit(h: AmountParser.Hit?): Any = if (h == null) JSONObject.NULL else JSONObject()
            .put("value", h.value)
            .put("raw", h.raw)
            .put("label", h.label)

        val candidates = JSONArray()
        parsed.all.forEach { candidates.put(hit(it)) }

        return JSONObject()
            .put("ok", true)
            .put("text", text.take(4000))
            .put("chars", text.length)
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
