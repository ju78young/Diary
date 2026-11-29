package com.nurungji.weeklydiary

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.media.ExifInterface
import android.net.Uri
import androidx.core.content.FileProvider
import java.io.File
import java.io.FileOutputStream

/**
 * 사진 추가 속도 개선 (v1.1.9) · 월별 메모 원본 화질 (v1.2.3)
 *
 * 폰 원본은 수천만 화소·수 MB 라서 WebView 가 그대로 디코드하면 몇 초씩 걸리고 메모리도 크게 쓴다.
 * 파일을 고른 직후 여기서 **먼저 긴 변 1080px 급으로 줄여**(inSampleSize 디코드 → EXIF 회전 보정 →
 * JPEG 0.78 압축) 캐시에 넣고, WebView 에는 그 가벼운 파일만 넘긴다.
 * 화면에 저장되는 규격(긴 변 1080px · JPEG 0.78)은 그대로다.
 *
 * 월별 메모(영수증·급여명세서·자산 캡처)만은 글자가 읽혀야 하므로 [MODE_MEMO] 로 부른다 —
 * 해상도를 줄이지 않고 원본 픽셀 수 그대로 넘기며, EXIF 회전이 걸린 사진만 회전을 굽고
 * (해상도 유지 · JPEG 95) 나머지는 고른 원본 파일을 그대로 쓴다.
 */
object PhotoPrep {

    const val MAX_SIDE = 1080
    const val QUALITY = 78

    /** 일간·계좌 사진 — 긴 변 1080px · JPEG 0.78 */
    const val MODE_DAILY = 0
    /** 월별 메모 사진 — 원본 해상도·화질 (줄이지 않는다) */
    const val MODE_MEMO = 1

    /** 원본 화질을 유지할 때 다시 담는 화질 — 회전 보정으로 한 번 인코딩해도 글자가 남는다 */
    const val MEMO_QUALITY = 95

    /** 원본을 한 번에 너무 작게 줄이면 결이 뭉개지므로, 목표의 1.5배 정도로 디코드한 뒤 마지막에 줄인다 */
    private const val DECODE_SIDE = 1620

    /** 고른 사진이 잠깐 머무는 캐시 — 1시간이 지난 것은 다음 선택 때 지운다 */
    private const val KEEP_MS = 60L * 60 * 1000

    /** 모드별 목표 긴 변 — 0 이면 줄이지 않는다(원본 화질) */
    fun maxSideFor(mode: Int): Int = if (mode == MODE_MEMO) 0 else MAX_SIDE

    /** 이 사진을 줄여야 하는가 — 월별 메모는 언제나 false (원본 해상도 유지) */
    fun shouldShrink(w: Int, h: Int, mode: Int): Boolean {
        val side = maxSideFor(mode)
        if (side <= 0 || w <= 0 || h <= 0) return false
        return Math.max(w, h) > side
    }

    /** inSampleSize 는 2의 거듭제곱 — 긴 변이 목표 이상이 되는 가장 작은 값 */
    fun sampleSizeFor(w: Int, h: Int, target: Int): Int {
        if (w <= 0 || h <= 0 || target <= 0) return 1
        var s = 1
        while (Math.max(w, h) / (s * 2) >= target) s *= 2
        return s
    }

    /** 긴 변을 maxSide 로 맞춘 결과 크기 (비율 유지, 최소 1px) — maxSide 가 0 이하면 원본 크기 그대로 */
    fun outSize(w: Int, h: Int, maxSide: Int): Pair<Int, Int> {
        if (w <= 0 || h <= 0) return 1 to 1
        if (maxSide <= 0) return w to h            // 월별 메모 — 해상도 축소 없음 (v1.2.3)
        val long = Math.max(w, h)
        if (long <= maxSide) return w to h
        val k = maxSide.toFloat() / long
        return Math.max(1, Math.round(w * k)) to Math.max(1, Math.round(h * k))
    }

    /** EXIF orientation(2~8) → 회전 각도 */
    fun rotationOf(orientation: Int): Int = when (orientation) {
        6, 5 -> 90          // ROTATE_90, TRANSPOSE
        3, 4 -> 180         // ROTATE_180, FLIP_VERTICAL
        8, 7 -> 270         // ROTATE_270, TRANSVERSE
        else -> 0
    }

    /** EXIF orientation 이 좌우를 뒤집는 경우인가 */
    fun mirroredOf(orientation: Int): Boolean =
        orientation == 2 || orientation == 4 || orientation == 5 || orientation == 7

    /** 사진의 EXIF 회전·뒤집기를 픽셀에 그대로 굽는 행렬 */
    fun orientationMatrix(orientation: Int): Matrix {
        val m = Matrix()
        val rotate = rotationOf(orientation)
        if (rotate != 0) m.postRotate(rotate.toFloat())
        if (mirroredOf(orientation)) m.postScale(-1f, 1f)
        return m
    }

    /** 캐시 폴더의 지난 사진을 지운다 */
    fun cleanCache(dir: File) {
        try {
            val now = System.currentTimeMillis()
            dir.listFiles()?.forEach { f ->
                if (f.isFile && now - f.lastModified() > KEEP_MS) f.delete()
            }
        } catch (t: Throwable) {
            // 지우지 못해도 그대로 둔다 (캐시라 시스템이 정리한다)
        }
    }

    fun uriFor(context: Context, file: File): Uri =
        FileProvider.getUriForFile(context, context.packageName + ".photo", file)

    /**
     * 고른 사진 한 장을 [mode] 에 맞춰 [outDir] 에 쓴다.
     *  - [MODE_DAILY]: 긴 변 1080px JPEG 0.78 — 빠른 저장·가벼운 보관
     *  - [MODE_MEMO] : 원본 해상도·화질 그대로 — 해상도를 줄이지 않고, EXIF 회전이 걸린 사진만
     *                  회전을 구워 JPEG 95 로 담는다(축소·저화질 재압축 없음)
     * 이미 그대로 쓰면 되는 경우(작은 사진·회전 없는 메모 사진)나 읽지 못하면 null —
     * 그러면 부른 쪽이 고른 원본 URI 를 그대로 쓴다.
     */
    fun prepare(context: Context, uri: Uri, outDir: File, mode: Int = MODE_DAILY): File? {
        return try {
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            context.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
                ?: return null
            val w = bounds.outWidth
            val h = bounds.outHeight
            if (w <= 0 || h <= 0) return null          // HEIF 등 이 기기에서 못 읽는 형식

            if (mode == MODE_MEMO) {
                // 월별 메모 — 해상도는 그대로. 회전 보정이 필요 없으면 파일을 건드리지 않는다.
                val orientation = readOrientation(context, uri)
                if (rotationOf(orientation) == 0 && !mirroredOf(orientation)) return null
                return writeJpeg(context, uri, outDir, orientation, w, h, maxSide = 0, quality = MEMO_QUALITY, decodeSide = 0)
            }

            if (Math.max(w, h) <= MAX_SIDE) return null
            return writeJpeg(context, uri, outDir, readOrientation(context, uri), w, h, maxSide = MAX_SIDE, quality = QUALITY, decodeSide = DECODE_SIDE)
        } catch (t: Throwable) {
            null
        }
    }

    /**
     * EXIF 회전·뒤집기를 픽셀에 굽고 [outDir] 에 JPEG 로 쓴다.
     *  - [maxSide] 가 0 이면 원본 해상도 그대로 (월별 메모), 아니면 긴 변을 그 값으로 줄인다
     *  - [decodeSide] 는 처음 디코드할 때의 목표 긴 변 (inSampleSize) — 0 이면 원본 해상도로 디코드
     */
    private fun writeJpeg(
        context: Context,
        uri: Uri,
        outDir: File,
        orientation: Int,
        srcW: Int,
        srcH: Int,
        maxSide: Int,
        quality: Int,
        decodeSide: Int
    ): File? {
        val opts = BitmapFactory.Options().apply {
            inSampleSize = sampleSizeFor(srcW, srcH, decodeSide)
            inPreferredConfig = Bitmap.Config.ARGB_8888
        }
        val decoded = context.contentResolver.openInputStream(uri)?.use {
            BitmapFactory.decodeStream(it, null, opts)
        } ?: return null

        val matrix = orientationMatrix(orientation)
        val (ow, oh) = outSize(decoded.width, decoded.height, maxSide)
        if (ow != decoded.width || oh != decoded.height) {
            matrix.postScale(ow.toFloat() / decoded.width, oh.toFloat() / decoded.height)
        }

        val out = Bitmap.createBitmap(decoded, 0, 0, decoded.width, decoded.height, matrix, true)
        if (out !== decoded) decoded.recycle()

        outDir.mkdirs()
        val file = File(outDir, "p" + System.currentTimeMillis() + "_" + Math.abs(uri.hashCode()) + ".jpg")
        val saved = try {
            FileOutputStream(file).use { fos -> out.compress(Bitmap.CompressFormat.JPEG, quality, fos) }
        } finally {
            out.recycle()
        }
        return if (!saved || !file.exists() || file.length() <= 0L) {
            file.delete()
            null
        } else file
    }

    private fun readOrientation(context: Context, uri: Uri): Int = try {
        context.contentResolver.openInputStream(uri)?.use { input ->
            ExifInterface(input).getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL)
        } ?: ExifInterface.ORIENTATION_NORMAL
    } catch (t: Throwable) {
        ExifInterface.ORIENTATION_NORMAL
    }
}
