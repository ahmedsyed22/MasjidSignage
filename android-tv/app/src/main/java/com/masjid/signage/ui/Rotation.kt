package com.masjid.signage.ui

import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.layout
import androidx.compose.ui.unit.Constraints

/**
 * Screen orientations an admin can pick per TV.
 *
 * The Onn box always outputs a landscape picture, so for a TV mounted on its side the app
 * rotates its own drawing instead of asking Android to rotate (TV boxes ignore that).
 */
object ScreenOrientation {
    const val LANDSCAPE = "landscape"

    /** TV turned 90° clockwise (its original top edge now on the right). */
    const val PORTRAIT_CW = "portrait_cw"

    /** TV turned 90° counter-clockwise (its original top edge now on the left). */
    const val PORTRAIT_CCW = "portrait_ccw"

    /** Degrees to rotate the content so it appears upright on the physically rotated TV. */
    fun contentRotation(orientation: String?): Float =
        when (orientation) {
            PORTRAIT_CW -> -90f
            PORTRAIT_CCW -> 90f
            else -> 0f
        }
}

/**
 * Rotates the content by a quarter turn and swaps width and height, so a tall layout
 * fills a landscape surface. A no-op for 0°.
 */
fun Modifier.quarterTurn(degrees: Float): Modifier =
    if (degrees % 360f == 0f) {
        this
    } else {
        this.layout { measurable, constraints ->
            val swapped =
                Constraints(
                    minWidth = constraints.minHeight,
                    maxWidth = constraints.maxHeight,
                    minHeight = constraints.minWidth,
                    maxHeight = constraints.maxWidth,
                )
            val placeable = measurable.measure(swapped)
            layout(placeable.height, placeable.width) {
                placeable.placeWithLayer(
                    x = (placeable.height - placeable.width) / 2,
                    y = (placeable.width - placeable.height) / 2,
                ) { rotationZ = degrees }
            }
        }
    }
