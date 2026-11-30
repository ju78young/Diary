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
 * 원본 화질 사진 (v1.3.3) · 사진 추가 속도 개선 (v1.1.9) · 월별 메모 원본 화질 (v1.2.3)
 *
 * v1.3.3 부터는 **일간·계좌 사진도 월별 메모와 똑같이 원본 해상도·화질**로 넣는다.
 * (v1.2.3 까지는 일간 사진을 긴 변 1080px · JPEG 0.78 로 줄여 담아, 영수증·캡처의 글자가
 *  알아볼 수 없을 만큼 뭉개졌다 — 사용자 제보 "다이어리에 첨부만하면 글자같은건 확인불가능 수준".)
 *
 * 하는 일은 두 가지뿐이다.
 *  - 고른 원본 파일을 그대로 넘겨도 되면(회전 보정이 필요 없는 보통 사진) 아무것도 하지 않는다 → null.
 *  - EXIF 회전·뒤집기가 걸린 사진만 회전을 픽셀에 굽고 **해상도를 줄이지 않고** JPEG 95 로 담는다.
 * 48MP 처럼 한 장에 수억 바이트를 쓰는 사진만 긴 변 [MAX_ORIGINAL_SIDE] 로 줄여 메모리 부족을 막는다.
 */
object PhotoPrep {

    /** 예전(v1.2.3 까지) 일간 사진 규격 — 새로 넣는 사진에는 쓰지 않는다 */
    const val MAX_SIDE = 1080
    const val QUALITY = 78

    /** 일간·계좌 사진 */
    const val MODE_DAILY = 0
    /** 월별 메모 사진 */
    const val MODE_MEMO = 1

    /** 원본 화질로 다시 담을 때의 화질 — 회전 보정으로 한 번 인코딩해도 글자가 남는다 */
    const val ORIGINAL_QUALITY = 95
    /** 예전 이름(월별 메모 시절) — 같은 값 */
    const val MEMO_QUALITY = ORIGINAL_QUALITY

    /** 원본 화질 상한 — 이보다 큰 사진(48MP 등)만 줄인다. 폰 사진 대부분(12MP·4000px)은 그대로 둔다 */
    const val MAX_ORIGINAL_SIDE = 4096

    /** 다시 담을 때 한 장이 쓸 수 있는 픽셀 상한 — 16MP(비트맵 64MB)를 넘으면 2의 거듭제곱으로 더 줄여 디코드한다 */
    const val MAX_DECODE_PIXELS = 16_000_000

    /** 고른 사진이 잠깐 머무는 캐시 — 1시간이 지난 것은 다음 선택 때 지운다 */
    private const val KEEP_MS = 60L * 60 * 1000

    /** 목표 긴 변 — 0 이면 줄이지 않는다(원본 화질). 일간·월별 메모 모두 0 (v1.3.3) */
    fun maxSideFor(mode: Int): Int = 0

    /** 다시 담으면서 줄여야 하는가 — 긴 변이 [MAX_ORIGINAL_SIDE] 를 넘는 아주 큰 사진만 true */
    fun shouldShrink(w: Int, h: Int, mode: Int = MODE_DAILY): Boolean {
        if (w <= 0 || h <= 0) return false
        return Math.max(w, h) > MAX_ORIGINAL_SIDE
    }

    /** 원본을 담을 때 줄일 목표 긴 변 — 0 이면 한 픽셀도 줄이지 않는다 */
    fun originalTargetSide(w: Int, h: Int): Int =
        if (shouldShrink(w, h)) MAX_ORIGINAL_SIDE else 0

    /** 원본을 다시 담을 때 inSampleSize — 픽셀 상한을 넘지 않는 가장 작은 2의 거듭제곱 (메모리 부족 방지) */
    fun decodeSampleFor(w: Int, h: Int, maxPixels: Int = MAX_DECODE_PIXELS): Int {
        if (w <= 0 || h <= 0 || maxPixels <= 0) return 1
        var s = 1
        while ((w / s).toLong() * (h / s).toLong() > maxPixels) s *= 2
        return s
    }

    /** inSampleSize 는 2의 거듭제곱 — 긴 변이 목표 이상이 되는 가장 작은 값 (예전 일간 축소용 계산) */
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
     * 고른 사진 한 장을 [outDir] 에 원본 화질로 쓴다.
     *  - 해상도를 줄이지 않는다. EXIF 회전이 걸린 사진만 회전을 구워 JPEG 95 로 담는다.
     *  - [MODE_DAILY]·[MODE_MEMO] 가 같은 규칙을 쓴다 (v1.3.3). 모드는 부르는 쪽 표시용으로만 남긴다.
     * 이미 그대로 쓰면 되는 경우(회전 없는 사진)나 읽지 못하면 null —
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

            val target = originalTargetSide(w, h)      // 0 = 한 픽셀도 줄이지 않는다
            val orientation = readOrientation(context, uri)
            val turned = rotationOf(orientation) != 0 || mirroredOf(orientation)
            // 원본 파일을 그대로 써도 되는 가장 흔한 경우 — 디코드도 인코딩도 하지 않는다
            if (target == 0 && !turned) return null
            return writeJpeg(context, uri, outDir, orientation, w, h,
                maxSide = target, quality = ORIGINAL_QUALITY)
        } catch (t: Throwable) {
            null
        }
    }

    /**
     * EXIF 회전·뒤집기를 픽셀에 굽고 [outDir] 에 JPEG 로 쓴다.
     *  - [maxSide] 가 0 이면 원본 해상도 그대로, 아니면 긴 변을 그 값으로 줄인다
     *  - 큰 사진을 줄일 때는 [decodeSampleFor] 로 먼저 디코드 크기를 줄여 메모리 부족을 막는다
     */
    private fun writeJpeg(
        context: Context,
        uri: Uri,
        outDir: File,
        orientation: Int,
        srcW: Int,
        srcH: Int,
        maxSide: Int,
        quality: Int
    ): File? {
        val opts = BitmapFactory.Options().apply {
            // 원본 화질이면 한 픽셀도 버리지 않게 디코드하고, 큰 사진을 줄이는 경우에만 픽셀 상한을 지킨다
            inSampleSize = if (maxSide > 0) decodeSampleFor(srcW, srcH) else 1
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
