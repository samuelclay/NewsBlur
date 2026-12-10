package com.newsblur.fragment

import android.app.Dialog
import android.graphics.Typeface
import android.os.Bundle
import android.text.Spannable
import android.text.SpannableString
import android.text.style.AbsoluteSizeSpan
import android.text.style.StyleSpan
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import com.google.android.material.bottomsheet.BottomSheetDialogFragment
import com.newsblur.R
import com.newsblur.databinding.StoryShortcutsDialogBinding
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.NewsBlurBottomSheet
import dagger.hilt.android.AndroidEntryPoint
import javax.inject.Inject

/**
 * StoryShortcutsFragment.kt shows story-reading keyboard shortcuts in a half-height Window Light bottom sheet.
 */
@AndroidEntryPoint
class StoryShortcutsFragment : BottomSheetDialogFragment() {
    @Inject
    lateinit var prefsRepo: PrefsRepo

    override fun onCreateDialog(savedInstanceState: Bundle?): Dialog = NewsBlurBottomSheet.createDialog(this)

    override fun onStart() {
        super.onStart()
        dialog?.let {
            NewsBlurBottomSheet.expandWithTheme(it, prefsRepo.getResolvedTheme(requireContext()))
            NewsBlurBottomSheet.configureHalfHeight(it, SHEET_HEIGHT_FRACTION)
        }
    }

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?,
    ): View {
        val theme = prefsRepo.getResolvedTheme(requireContext())
        val binding = StoryShortcutsDialogBinding.inflate(inflater, container, false)
        binding.shortcutsCard.background = NewsBlurBottomSheet.makeCardDrawable(requireContext(), theme, 14f)

        SpannableString(getString(R.string.short_share_this_story_key))
            .apply {
                shiftKeySpannable()
            }.also {
                binding.txtShareStoryKey.text = it
            }

        SpannableString(getString(R.string.short_page_up_key))
            .apply {
                shiftKeySpannable()
            }.also {
                binding.txtPageUpKey.text = it
            }

        return NewsBlurBottomSheet.buildSheetContainer(
            context = requireContext(),
            title = getString(R.string.stories_shortcuts),
            theme = theme,
            onClose = { dismiss() },
            contentView = binding.root,
            flexibleContent = true,
        )
    }

    private fun SpannableString.shiftKeySpannable() {
        setSpan(
            AbsoluteSizeSpan(18, true),
            0,
            1,
            Spannable.SPAN_INCLUSIVE_INCLUSIVE,
        )
        setSpan(
            StyleSpan(Typeface.BOLD),
            0,
            1,
            Spannable.SPAN_INCLUSIVE_INCLUSIVE,
        )
    }

    companion object {
        private const val SHEET_HEIGHT_FRACTION = 0.62f
    }
}
