package com.newsblur.fragment

import android.app.Dialog
import android.content.ClipData
import android.content.ClipboardManager
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import com.google.android.material.bottomsheet.BottomSheetDialogFragment
import com.newsblur.R
import com.newsblur.databinding.NewsletterDialogBinding
import com.newsblur.design.ReaderSheetPalette
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.NewsBlurBottomSheet
import com.newsblur.util.setViewGone
import com.newsblur.util.setViewVisible
import dagger.hilt.android.AndroidEntryPoint
import javax.inject.Inject

/**
 * NewslettersFragment.kt presents the user's forwarding email address inside a fitted Window Light bottom sheet.
 */
@AndroidEntryPoint
class NewslettersFragment : BottomSheetDialogFragment() {
    @Inject
    lateinit var prefsRepo: PrefsRepo

    override fun onCreateDialog(savedInstanceState: Bundle?): Dialog = NewsBlurBottomSheet.createDialog(this)

    override fun onStart() {
        super.onStart()
        dialog?.let { NewsBlurBottomSheet.expandWithTheme(it, prefsRepo.getResolvedTheme(requireContext())) }
    }

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?,
    ): View {
        val theme = prefsRepo.getResolvedTheme(requireContext())
        val binding = NewsletterDialogBinding.inflate(inflater, container, false)
        val emailAddress = generateEmail()

        binding.txtEmail.text = emailAddress
        binding.txtEmail.setTextColor(ReaderSheetPalette.textPrimaryArgb(theme))
        binding.txtEmail.background = NewsBlurBottomSheet.makeCardDrawable(requireContext(), theme, 13f)
        binding.btnSetup.setTextColor(ReaderSheetPalette.selectionAccentArgb(theme))
        binding.txtSetup.setTextColor(ReaderSheetPalette.textSecondaryArgb(theme))
        binding.btnSetup.setOnClickListener {
            binding.btnSetup.setViewGone()
            binding.txtSetup.setViewVisible()
        }

        return NewsBlurBottomSheet.buildSheetContainer(
            context = requireContext(),
            title = getString(R.string.forwarding_email_address),
            theme = theme,
            onClose = { dismiss() },
            contentView = binding.root,
            primaryLabel = getString(R.string.copy_email),
            onPrimary = {
                copyToClipboard(emailAddress)
                dismiss()
            },
        )
    }

    private fun generateEmail(): String {
        val username = prefsRepo.getUserName()
        val extToken = prefsRepo.getExtToken()
        return if (username.isNullOrBlank() || extToken.isNullOrBlank()) {
            "Error generating forwarding email address"
        } else {
            "$username-$extToken@newsletters.newsblur.com"
        }
    }

    private fun copyToClipboard(message: String) {
        val clipboardManager = requireContext().getSystemService(ClipboardManager::class.java)
        val clipData = ClipData.newPlainText("NewsBlur email forwarding", message)
        clipboardManager.setPrimaryClip(clipData)
    }
}
