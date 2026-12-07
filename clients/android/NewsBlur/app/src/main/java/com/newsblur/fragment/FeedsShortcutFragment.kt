package com.newsblur.fragment

import android.app.Dialog
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import com.google.android.material.bottomsheet.BottomSheetDialogFragment
import com.newsblur.R
import com.newsblur.databinding.FeedsShortcutsDialogBinding
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.NewsBlurBottomSheet
import dagger.hilt.android.AndroidEntryPoint
import javax.inject.Inject

/**
 * FeedsShortcutFragment.kt shows feed-list keyboard shortcuts in a half-height Window Light bottom sheet.
 */
@AndroidEntryPoint
class FeedsShortcutFragment : BottomSheetDialogFragment() {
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
        val binding = FeedsShortcutsDialogBinding.inflate(inflater, container, false)
        binding.shortcutsCard.background = NewsBlurBottomSheet.makeCardDrawable(requireContext(), theme, 14f)

        return NewsBlurBottomSheet.buildSheetContainer(
            context = requireContext(),
            title = getString(R.string.feeds_shortcuts),
            theme = theme,
            onClose = { dismiss() },
            contentView = binding.root,
            flexibleContent = true,
        )
    }

    companion object {
        private const val SHEET_HEIGHT_FRACTION = 0.62f
    }
}
