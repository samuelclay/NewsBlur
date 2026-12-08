package com.newsblur.delegate

import android.view.View
import androidx.appcompat.widget.TooltipCompat
import androidx.core.view.AccessibilityDelegateCompat
import androidx.core.view.ViewCompat
import androidx.core.view.accessibility.AccessibilityNodeInfoCompat
import androidx.fragment.app.FragmentActivity
import com.newsblur.fragment.ReaderStyleSheet
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.ReaderAppearanceArea
import java.util.function.Supplier

/**
 * ReaderStyleButton.kt: the toolbar button that opens the Style screen (ReaderStyleSheet.kt) on the area its
 * screen shows. The feed list has one in its top bar (activity_main.xml); the story list and an open
 * story have one in the app bar (toolbar_newsblur.xml). The Style rows in those screens' menus open the same screen.
 */
object ReaderStyleButton {
    @JvmStatic
    fun bind(
        button: View,
        activity: FragmentActivity,
        area: ReaderAppearanceArea,
    ) {
        bind(button, activity, Supplier { area })
    }

    @JvmStatic
    fun bind(
        button: View,
        activity: FragmentActivity,
        areaSupplier: Supplier<ReaderAppearanceArea>,
    ) {
        button.visibility = View.VISIBLE
        TooltipCompat.setTooltipText(button, button.contentDescription)
        button.setOnClickListener { ReaderStyleSheet.show(activity.supportFragmentManager, areaSupplier.get()) }
        // TalkBack reads the preset in use after the button's name. It is asked for each time, so a preset
        // chosen on the Style screen or a switched List/Magazine/Grid mode is never stale here.
        ViewCompat.setAccessibilityDelegate(
            button,
            object : AccessibilityDelegateCompat() {
                override fun onInitializeAccessibilityNodeInfo(
                    host: View,
                    info: AccessibilityNodeInfoCompat,
                ) {
                    super.onInitializeAccessibilityNodeInfo(host, info)
                    info.stateDescription = ReaderAppearance(host.context).currentPresetTitle(host.context, areaSupplier.get())
                }
            },
        )
    }
}
