package com.masjid.signage.ui

import android.graphics.Bitmap
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.FilterQuality
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.unit.dp
import com.google.zxing.BarcodeFormat
import com.google.zxing.EncodeHintType
import com.google.zxing.qrcode.QRCodeWriter
import com.google.zxing.qrcode.decoder.ErrorCorrectionLevel

/** Generates the QR locally with ZXing, so it shows even when the TV is offline. */
fun qrImageBitmap(
    content: String,
    sizePx: Int = 512,
): ImageBitmap? =
    runCatching {
        val hints =
            mapOf(
                EncodeHintType.MARGIN to 1,
                EncodeHintType.ERROR_CORRECTION to ErrorCorrectionLevel.M,
            )
        val matrix = QRCodeWriter().encode(content, BarcodeFormat.QR_CODE, sizePx, sizePx, hints)
        val w = matrix.width
        val h = matrix.height
        val pixels =
            IntArray(w * h) { i ->
                if (matrix.get(i % w, i / w)) android.graphics.Color.BLACK else android.graphics.Color.WHITE
            }
        Bitmap.createBitmap(pixels, w, h, Bitmap.Config.ARGB_8888).asImageBitmap()
    }.getOrNull()

@Composable
fun QrCodeImage(
    content: String,
    modifier: Modifier = Modifier,
    framed: Boolean = true,
) {
    val bitmap = remember(content) { if (content.isBlank()) null else qrImageBitmap(content) }
    Box(
        if (framed) {
            modifier
                .clip(RoundedCornerShape(10.dp))
                .background(Color.White)
                .padding(6.dp)
        } else {
            modifier.background(Color.White)
        },
    ) {
        if (bitmap != null) {
            Image(
                bitmap = bitmap,
                contentDescription = "Donation QR code",
                filterQuality = FilterQuality.None,
                modifier = Modifier.fillMaxSize(),
            )
        }
    }
}
