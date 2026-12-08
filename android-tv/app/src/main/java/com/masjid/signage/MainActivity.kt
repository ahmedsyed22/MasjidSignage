package com.masjid.signage

import android.content.Intent
import android.os.Bundle
import android.view.KeyEvent
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.viewModels
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import com.masjid.signage.ui.MasjidRoot
import com.masjid.signage.ui.theme.MasjidTheme

class MainActivity : ComponentActivity() {
    private val vm: MainViewModel by viewModels()

    /** After a long press opens the menu, ignore that OK press so it doesn't click a menu button. */
    private var swallowOkUntilRelease = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // Never let the TV sleep or start its screensaver while the signage is showing.
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        WindowInsetsControllerCompat(window, window.decorView).apply {
            hide(WindowInsetsCompat.Type.systemBars())
            systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        }
        handleProvisioning(intent)
        setContent {
            MasjidTheme { MasjidRoot(vm) }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleProvisioning(intent)
    }

    /**
     * Lets an installer pair a TV from a laptop without typing on the remote:
     *   adb shell am start -n com.masjid.signage/.MainActivity \
     *     --es server_url https://yourname.pythonanywhere.com --es screen_code HALL-01 --es pin 123456
     */
    private fun handleProvisioning(intent: Intent?) {
        val server = intent?.getStringExtra(EXTRA_SERVER) ?: return
        val code = intent.getStringExtra(EXTRA_SCREEN) ?: return
        val pin = intent.getStringExtra(EXTRA_PIN) ?: return
        vm.pair(server, code, pin)
    }

    override fun dispatchKeyEvent(event: KeyEvent): Boolean {
        if (swallowOkUntilRelease && isOkKey(event.keyCode)) {
            if (event.action == KeyEvent.ACTION_UP) swallowOkUntilRelease = false
            return true
        }
        return super.dispatchKeyEvent(event)
    }

    private fun isOkKey(keyCode: Int) =
        keyCode == KeyEvent.KEYCODE_DPAD_CENTER ||
            keyCode == KeyEvent.KEYCODE_ENTER ||
            keyCode == KeyEvent.KEYCODE_NUMPAD_ENTER

    override fun onKeyDown(
        keyCode: Int,
        event: KeyEvent,
    ): Boolean {
        when (keyCode) {
            KeyEvent.KEYCODE_MENU, KeyEvent.KEYCODE_SETTINGS, KeyEvent.KEYCODE_INFO -> {
                vm.toggleMenu()
                return true
            }
            KeyEvent.KEYCODE_DPAD_CENTER, KeyEvent.KEYCODE_ENTER, KeyEvent.KEYCODE_NUMPAD_ENTER -> {
                // Unhandled by the UI (i.e. the signage screen is showing): watch for a long press.
                event.startTracking()
                return true
            }
        }
        return super.onKeyDown(keyCode, event)
    }

    override fun onKeyLongPress(
        keyCode: Int,
        event: KeyEvent,
    ): Boolean {
        if (isOkKey(keyCode)) {
            swallowOkUntilRelease = true
            vm.openMenu()
            return true
        }
        return super.onKeyLongPress(keyCode, event)
    }

    private companion object {
        const val EXTRA_SERVER = "server_url"
        const val EXTRA_SCREEN = "screen_code"
        const val EXTRA_PIN = "pin"
    }
}
