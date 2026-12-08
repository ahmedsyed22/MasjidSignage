package com.masjid.signage.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusDirection
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.tv.material3.Button
import androidx.tv.material3.Text
import com.masjid.signage.PairingUiState
import com.masjid.signage.ui.theme.MasjidColors

/** First-run screen. Fully usable with the Onn remote's D-pad and on-screen keyboard. */
@Composable
fun PairingScreen(
    initialServer: String,
    initialScreenCode: String,
    state: PairingUiState,
    lastError: String?,
    onPair: (server: String, screenCode: String, pin: String) -> Unit,
) {
    var server by rememberSaveable { mutableStateOf(initialServer) }
    var code by rememberSaveable { mutableStateOf(initialScreenCode) }
    var pin by rememberSaveable { mutableStateOf("") }
    val firstField = remember { FocusRequester() }
    LaunchedEffect(Unit) { runCatching { firstField.requestFocus() } }

    Box(Modifier.fillMaxSize().padding(horizontal = 48.dp, vertical = 27.dp), contentAlignment = Alignment.Center) {
        Row(horizontalArrangement = Arrangement.spacedBy(48.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.width(330.dp)) {
                Text("Masjid Signage", color = MasjidColors.Gold, fontSize = 34.sp, fontWeight = FontWeight.Bold)
                Spacer(Modifier.height(12.dp))
                Text(
                    "Pair this TV with your masjid's admin panel.\n\n" +
                        "1. In the admin panel open Screens → Manage for this TV.\n" +
                        "2. Enter the server address, screen code and 6-digit PIN shown there.\n\n" +
                        "Use the D-pad to move between fields and press OK to type.",
                    color = MasjidColors.Cream,
                    fontSize = 15.sp,
                    lineHeight = 22.sp,
                )
            }
            Column(
                Modifier
                    .width(440.dp)
                    .background(MasjidColors.Panel, RoundedCornerShape(18.dp))
                    .padding(28.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                TvTextField(
                    "Server URL",
                    server,
                    { server = it },
                    KeyboardType.Uri,
                    ImeAction.Next,
                    Modifier.focusRequester(firstField),
                )
                TvTextField("Screen code", code, { code = it.uppercase() }, KeyboardType.Ascii, ImeAction.Next)
                TvTextField(
                    "Pairing PIN",
                    pin,
                    { v -> pin = v.filter { it.isDigit() }.take(6) },
                    KeyboardType.NumberPassword,
                    ImeAction.Done,
                )
                Button(onClick = { onPair(server, code, pin) }, enabled = !state.busy, modifier = Modifier.fillMaxWidth()) {
                    Text(if (state.busy) "Pairing…" else "Pair this TV", fontSize = 18.sp)
                }
                val error = state.error ?: lastError
                if (error != null) Text(error, color = MasjidColors.Danger, fontSize = 14.sp)
            }
        }
    }
}

@Composable
private fun TvTextField(
    label: String,
    value: String,
    onValueChange: (String) -> Unit,
    keyboardType: KeyboardType,
    imeAction: ImeAction,
    modifier: Modifier = Modifier,
) {
    val focusManager = LocalFocusManager.current
    var focused by remember { mutableStateOf(false) }
    Column {
        Text(label, color = MasjidColors.TextDim, fontSize = 13.sp)
        Spacer(Modifier.height(4.dp))
        BasicTextField(
            value = value,
            onValueChange = onValueChange,
            singleLine = true,
            textStyle = TextStyle(color = Color.White, fontSize = 20.sp),
            cursorBrush = SolidColor(MasjidColors.Gold),
            keyboardOptions = KeyboardOptions(keyboardType = keyboardType, imeAction = imeAction),
            keyboardActions =
                KeyboardActions(
                    onNext = { focusManager.moveFocus(FocusDirection.Down) },
                    onDone = { focusManager.moveFocus(FocusDirection.Down) },
                ),
            modifier =
                modifier
                    .fillMaxWidth()
                    .onFocusChanged { focused = it.isFocused }
                    // Text fields otherwise trap D-pad up/down on TV.
                    .onPreviewKeyEvent { e ->
                        if (e.type != KeyEventType.KeyDown) return@onPreviewKeyEvent false
                        when (e.key) {
                            Key.DirectionDown -> focusManager.moveFocus(FocusDirection.Down)
                            Key.DirectionUp -> focusManager.moveFocus(FocusDirection.Up)
                            else -> false
                        }
                    }.border(2.dp, if (focused) MasjidColors.Gold else Color(0x55FFFFFF), RoundedCornerShape(10.dp))
                    .background(Color(0x33000000), RoundedCornerShape(10.dp))
                    .padding(horizontal = 14.dp, vertical = 12.dp),
        )
    }
}
