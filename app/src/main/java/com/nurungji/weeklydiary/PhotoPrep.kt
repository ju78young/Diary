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
 * 사진 추가 속도 개선 (v1.1.9)
 *
 * 폰 원본은 수천만 화소·수 MB 라서 WebView 가 그대로 디코드하면 몇 초씩 걸리고 메모리도 크게 쓴다.
 * 파일을 고른 직후 여기서 **먼저 긴 변 1080px 급으로 줄여**(inSampleSize 디코드 → EXIF 회전 보정 →
 * JPEG 0.78 압축) 캐시에 넣고, WebView 에는 그 가벼운 파일만 넘긴다.
 * 화면에 저장되는 규격(긴 변 1080px · JPEG 0.78)은 그대로다.
 */
object PhotoPrep {

    const val MAX_SIDE = 1080
    const val QUALITY = 78

    /** 원본을 한 번에 너무 작게 줄이면 결이 뭉개지므로, 목표의 1.5배 정도로 디코드한 뒤 마지막에 줄인다 */
    private const val DECODE_SIDE = 1620

    /** 고른 사진이 잠깐 머무는 캐시 — 1시간이 지난 것은 다음 선택 때 지운다 */
    private const val KEEP_MS = 60L * 60 * 1000

    /** inSampleSize 는 2의 거듭제곱 — 긴 변이 목표 이상이 되는 가장 작은 값 */
    fun sampleSizeFor(w: Int, h: Int, target: Int): Int {
        if (w <= 0 || h <= 0 || target <= 0) return 1
        var s = 1
        while (Math.max(w, h) / (s * 2) >= target) s *= 2
        return s
    }

    /** 긴 변을 maxSide 로 맞춘 결과 크기 (비율 유지, 최소 1px) */
    fun outSize(w: Int, h: Int, maxSide: Int): Pair<Int, Int> {
        if (w <= 0 || h <= 0) return 1 to 1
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
     * 고른 사진 한 장을 긴 변 1080px JPEG 로 줄여 [outDir] 에 쓴다.
     * 이미 작은 사진이거나(그대로 두면 된다) 읽지 못하면 null — 그러면 부른 쪽이 원본 URI 를 쓴다.
     */
    fun prepare(context: Context, uri: Uri, outDir: File): File? {
        return try {
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            context.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
                ?: return null
            val w = bounds.outWidth
            val h = bounds.outHeight
            if (w <= 0 || h <= 0) return null          // HEIF 등 이 기기에서 못 읽는 형식
            if (Math.max(w, h) <= MAX_SIDE) return null

            val opts = BitmapFactory.Options().apply {
                inSampleSize = sampleSizeFor(w, h, DECODE_SIDE)
                inPreferredConfig = Bitmap.Config.ARGB_8888
            }
            val decoded = context.contentResolver.openInputStream(uri)?.use {
                BitmapFactory.decodeStream(it, null, opts)
            } ?: return null

            val orientation = readOrientation(context, uri)
            val matrix = orientationMatrix(orientation)
            val (ow, oh) = outSize(decoded.width, decoded.height, MAX_SIDE)
            matrix.postScale(ow.toFloat() / decoded.width, oh.toFloat() / decoded.height)

            val out = Bitmap.createBitmap(decoded, 0, 0, decoded.width, decoded.height, matrix, true)
            if (out !== decoded) decoded.recycle()

            outDir.mkdirs()
            val file = File(outDir, "p" + System.currentTimeMillis() + "_" + Math.abs(uri.hashCode()) + ".jpg")
            val saved = try {
                FileOutputStream(file).use { fos -> out.compress(Bitmap.CompressFormat.JPEG, QUALITY, fos) }
            } finally {
                out.recycle()
            }
            if (!saved || !file.exists() || file.length() <= 0L) {
                file.delete()
                null
            } else file
        } catch (t: Throwable) {
            null
        }
    }

    private fun readOrientation(context: Context, uri: Uri): Int = try {
        context.contentResolver.openInputStream(uri)?.use { input ->
            ExifInterface(input).getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL)
        } ?: ExifInterface.ORIENTATION_NORMAL
    } catch (t: Throwable) {
        ExifInterface.ORIENTATION_NORMAL
    }
}
