package com.newsblur.team

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.TextUtils
import android.text.style.ForegroundColorSpan
import android.text.style.RelativeSizeSpan
import android.text.style.StyleSpan
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.annotation.DrawableRes
import androidx.core.view.ViewCompat
import com.newsblur.R
import com.newsblur.design.AiClassifierPalette
import com.newsblur.util.UIUtils

/**
 * TeamDialogSidebarViews.kt: renders the Team dialog's 4-section grouped left sidebar / drawer and
 * phone section header bar for TeamDialogActivity.kt (activity_team_dialog_sidebar.xml).
 *
 * Every color resolves from AiClassifierPalette.Colors across Light, Sepia, Dark, and Black themes
 * with zero raw hex literals.
 */
class TeamDialogSidebarViews(
    private val context: Context,
    private val views: TeamSheetViews,
) {
    private val colors get() = views.colors

    private fun dp(value: Int) = UIUtils.dp2px(context, value)

    /** Draws the full sidebar/drawer navigation rail: team identity header + 4 uppercase sections + 13 icon-badged tabs. */
    fun renderSidebar(
        container: LinearLayout,
        team: TeamPayload,
        activeTab: TeamDialogActivity.Tab,
        onSelectTab: (TeamDialogActivity.Tab) -> Unit,
    ) {
        container.removeAllViews()
        container.addView(buildTeamHeader(team))
        container.addView(
            View(context).apply { setBackgroundColor(colors.cardBorder) },
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(1)),
        )

        val navList =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(dp(8), dp(6), dp(8), dp(12))
            }
        val locale = context.resources.configuration.locales[0]
        TeamDialogRules.navSections(team).forEachIndexed { sectionIndex, group ->
            val header =
                TextView(context).apply {
                    text = context.getString(group.section.label).uppercase(locale)
                    textSize = 10.5f
                    setTypeface(typeface, Typeface.BOLD)
                    letterSpacing = 0.08f
                    setTextColor(colors.textSecondary)
                    textAlignment = View.TEXT_ALIGNMENT_VIEW_START
                    setPadding(dp(10), dp(if (sectionIndex == 0) 6 else 14), dp(10), dp(4))
                }
            ViewCompat.setAccessibilityHeading(header, true)
            navList.addView(
                header,
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT),
            )
            group.tabs.forEach { item ->
                navList.addView(
                    buildNavItem(item, selected = item == activeTab, onClick = { onSelectTab(item) }),
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        bottomMargin = dp(2)
                    },
                )
            }
        }
        container.addView(
            navList,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT),
        )
    }

    /**
     * Draws the sticky section header bar right below the toolbar:
     * - Phone (< 680dp): `[icon] Active Tab Title  •  Section    [Sections ☰]`, clickable anywhere to open the drawer.
     * - Wide (>= 680dp): `[icon] Active Tab Title  •  Section` with optional status pill on the right.
     */
    fun renderSectionHeader(
        bar: LinearLayout,
        activeTab: TeamDialogActivity.Tab,
        permanentSidebar: Boolean,
        pill: String?,
        onOpenDrawer: () -> Unit,
    ) {
        bar.removeAllViews()
        bar.setBackgroundColor(colors.cardBackground)

        bar.addView(iconBadge(activeTab.icon, activeTab.accent, boxDp = 26, iconDp = 15, radiusDp = 7))

        val tabLabel = context.getString(activeTab.label)
        val sectionLabel = context.getString(activeTab.section.label)
        val headingText =
            SpannableStringBuilder().apply {
                val titleStart = length
                append(tabLabel)
                setSpan(StyleSpan(Typeface.BOLD), titleStart, length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                setSpan(ForegroundColorSpan(colors.textPrimary), titleStart, length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)

                val metaStart = length
                append("  •  ")
                append(sectionLabel)
                setSpan(RelativeSizeSpan(0.84f), metaStart, length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                setSpan(ForegroundColorSpan(colors.textSecondary), metaStart, length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            }
        val titleView =
            TextView(context).apply {
                text = headingText
                textSize = 15f
                maxLines = 1
                ellipsize = TextUtils.TruncateAt.END
                textAlignment = View.TEXT_ALIGNMENT_VIEW_START
            }
        bar.addView(
            titleView,
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
                marginStart = dp(10)
            },
        )

        if (!permanentSidebar) {
            val toggle =
                LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    background = views.rounded(colors.neutralBackground, colors.cardBorder, radiusDp = 8)
                    setPadding(dp(10), dp(6), dp(10), dp(6))
                    isClickable = true
                    isFocusable = true
                    contentDescription = context.getString(R.string.team_nav_open_sections)
                    addView(
                        TextView(context).apply {
                            text = context.getString(R.string.team_nav_sections)
                            textSize = 12.5f
                            setTypeface(typeface, Typeface.BOLD)
                            setTextColor(colors.textPrimary)
                            maxLines = 1
                        },
                    )
                    addView(
                        views.glyph(R.drawable.ic_team_nav_menu, colors.textPrimary, 14),
                        LinearLayout.LayoutParams(dp(14), dp(14)).apply { marginStart = dp(6) },
                    )
                    setOnClickListener { onOpenDrawer() }
                }
            bar.addView(
                toggle,
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    marginStart = dp(8)
                },
            )
            bar.isClickable = true
            bar.isFocusable = true
            bar.contentDescription = "$tabLabel, $sectionLabel. ${context.getString(R.string.team_nav_open_sections)}"
            bar.setOnClickListener { onOpenDrawer() }
        } else {
            bar.isClickable = false
            bar.isFocusable = false
            bar.contentDescription = null
            bar.setOnClickListener(null)
            if (!pill.isNullOrBlank()) {
                bar.addView(
                    statusPillView(pill),
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        marginStart = dp(10)
                    },
                )
            }
        }
    }

    /** Renders a compact feedback pill at the top of the phone content area when a save/copy status is active. */
    fun renderStatusPill(
        content: LinearLayout,
        pill: String?,
    ) {
        if (pill.isNullOrBlank()) return
        content.addView(
            statusPillView(pill),
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = dp(8)
            },
        )
    }

    private fun buildTeamHeader(team: TeamPayload): LinearLayout {
        val header =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(14), dp(14), dp(14), dp(12))
            }
        header.addView(iconBadge(R.drawable.ic_team_people, AiClassifierPalette.NavAccent.BLUE, boxDp = 28, iconDp = 16, radiusDp = 7))

        val identity = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
        identity.addView(
            TextView(context).apply {
                text = team.name
                textSize = 14f
                setTypeface(typeface, Typeface.BOLD)
                setTextColor(colors.textPrimary)
                maxLines = 1
                ellipsize = TextUtils.TruncateAt.END
                textAlignment = View.TEXT_ALIGNMENT_VIEW_START
            },
        )
        val count = team.members.size
        val subtitleParts =
            buildList {
                if (count > 0) add(context.resources.getQuantityString(R.plurals.team_member_count, count, count))
                add(context.getString(TeamDialogRules.planName(team.plan)))
            }
        identity.addView(
            TextView(context).apply {
                text = subtitleParts.joinToString("  ·  ")
                textSize = 11.5f
                setTextColor(colors.textSecondary)
                maxLines = 1
                ellipsize = TextUtils.TruncateAt.END
                textAlignment = View.TEXT_ALIGNMENT_VIEW_START
                setPadding(0, dp(2), 0, 0)
            },
        )
        header.addView(
            identity,
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
                marginStart = dp(10)
            },
        )
        return header
    }

    private fun buildNavItem(
        tab: TeamDialogActivity.Tab,
        selected: Boolean,
        onClick: () -> Unit,
    ): LinearLayout {
        val row =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                minimumHeight = dp(40)
                setPadding(dp(10), dp(6), dp(10), dp(6))
                isClickable = true
                isFocusable = true
                isSelected = selected
                background =
                    if (selected) {
                        views.rounded(colors.sidebarActiveBackground, colors.sidebarActiveBorder, radiusDp = 8)
                    } else {
                        null
                    }
                setOnClickListener { onClick() }
            }
        row.addView(iconBadge(tab.icon, tab.accent, boxDp = 24, iconDp = 14, radiusDp = 6))
        row.addView(
            TextView(context).apply {
                text = context.getString(tab.label)
                textSize = 13.5f
                setTextColor(colors.textPrimary)
                if (selected) setTypeface(typeface, Typeface.BOLD)
                maxLines = 1
                ellipsize = TextUtils.TruncateAt.END
                textAlignment = View.TEXT_ALIGNMENT_VIEW_START
            },
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
                marginStart = dp(10)
            },
        )
        return row
    }

    private fun iconBadge(
        @DrawableRes icon: Int,
        accent: AiClassifierPalette.NavAccent,
        boxDp: Int,
        iconDp: Int,
        radiusDp: Int,
    ): FrameLayout {
        val accentColors = colors.navAccent(accent)
        return FrameLayout(context).apply {
            layoutParams = LinearLayout.LayoutParams(dp(boxDp), dp(boxDp))
            background =
                GradientDrawable().apply {
                    setColor(accentColors.badgeBackground)
                    cornerRadius = dp(radiusDp).toFloat()
                }
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            addView(
                ImageView(context).apply {
                    setImageResource(icon)
                    imageTintList = ColorStateList.valueOf(accentColors.iconTint)
                    importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                },
                FrameLayout.LayoutParams(dp(iconDp), dp(iconDp), Gravity.CENTER),
            )
        }
    }

    private fun statusPillView(pill: String): TextView =
        TextView(context).apply {
            text = pill
            textSize = 12f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(colors.focusText)
            background = views.rounded(colors.focusBackground, colors.accent, radiusDp = 12)
            setPadding(dp(10), dp(4), dp(10), dp(4))
            maxLines = 1
            ellipsize = TextUtils.TruncateAt.END
        }
}
