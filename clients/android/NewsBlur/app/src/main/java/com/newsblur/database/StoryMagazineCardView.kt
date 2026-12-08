package com.newsblur.database

import android.content.Context
import android.view.View
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import com.newsblur.util.StoryMagazineLayout
import com.newsblur.util.StoryMagazineSlotRole
import com.newsblur.view.AspectFrameLayout
import com.newsblur.view.StoryCardImageView

/**
 * StoryMagazineCardView.kt is the recycling-safe native View container for all 16 Magazine
 * presets (`sm_layout`). It wraps an inner `surface` inside a transparent FrameLayout so
 * ReturnedStoryHighlight.kt can tint the outer view without corrupting rounded cards or borders.
 * Its child hierarchy is cached by [builtKey] (`layout|role|isWide|placement`).
 */
class StoryMagazineCardView(
    context: Context,
) : FrameLayout(context) {
    internal var builtKey: String? = null
    internal var builtLayout: StoryMagazineLayout? = null
    internal var builtRole: StoryMagazineSlotRole = StoryMagazineSlotRole.SINGLE

    internal var surface: View? = null
    internal var aspectHost: AspectFrameLayout? = null
    internal var topRuleView: View? = null
    internal var accentTickView: View? = null
    internal var ornamentView: View? = null
    internal var insetBar: View? = null
    internal var spineBar: View? = null
    internal var imageView: StoryCardImageView? = null
    internal var quotePanel: LinearLayout? = null
    internal var quoteMarkView: TextView? = null
    internal var quoteTextView: TextView? = null
    internal var headerBand: LinearLayout? = null
    internal var siteRow: LinearLayout? = null
    internal var siteChip: LinearLayout? = null
    internal var domainPill: TextView? = null
    internal var seamPill: TextView? = null
    internal var overlapSheet: FrameLayout? = null
    internal var overlapSheetInner: LinearLayout? = null
    internal var dotView: View? = null
    internal var faviconView: ImageView? = null
    internal var siteNameView: TextView? = null
    internal var savedIcon: ImageView? = null
    internal var sharedIcon: ImageView? = null
    internal var topTimeView: TextView? = null
    internal var topTagView: TextView? = null
    internal var kickerView: TextView? = null
    internal var indexView: TextView? = null
    internal var titleView: TextView? = null
    internal var previewView: TextView? = null
    internal var footerRow: LinearLayout? = null
    internal var footerLeftView: TextView? = null
    internal var footerTagView: TextView? = null
    internal var scrimView: View? = null
    internal var coverOutlineView: View? = null
    internal var bodyFadeViews: MutableList<View> = mutableListOf()

    internal var lastBindData: StoryCardBindData? = null
    internal var lastReadChoice: String = "fade"
    internal var lastImageFailedHash: String? = null

    init {
        clipChildren = false
        clipToPadding = false
        layoutParams =
            LayoutParams(
                LayoutParams.MATCH_PARENT,
                LayoutParams.WRAP_CONTENT,
            )
    }

    internal fun resetSlots() {
        removeAllViews()
        surface = null
        aspectHost = null
        topRuleView = null
        accentTickView = null
        ornamentView = null
        insetBar = null
        spineBar = null
        imageView = null
        quotePanel = null
        quoteMarkView = null
        quoteTextView = null
        headerBand = null
        siteRow = null
        siteChip = null
        domainPill = null
        seamPill = null
        overlapSheet = null
        overlapSheetInner = null
        dotView = null
        faviconView = null
        siteNameView = null
        savedIcon = null
        sharedIcon = null
        topTimeView = null
        topTagView = null
        kickerView = null
        indexView = null
        titleView = null
        previewView = null
        footerRow = null
        footerLeftView = null
        footerTagView = null
        scrimView = null
        coverOutlineView = null
        bodyFadeViews.clear()
    }
}
