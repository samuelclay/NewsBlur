package com.newsblur.activity

import android.content.Intent
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import com.newsblur.R
import com.newsblur.databinding.ActivityShareExternalStoryBinding
import com.newsblur.design.ReaderSheetPalette
import com.newsblur.network.StoryApi
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.EdgeToEdgeUtil.applyTheme
import com.newsblur.util.EdgeToEdgeUtil.applyView
import com.newsblur.util.NewsBlurBottomSheet
import com.newsblur.util.executeAsyncTask
import com.newsblur.util.setViewGone
import com.newsblur.util.setViewVisible
import dagger.hilt.android.AndroidEntryPoint
import javax.inject.Inject
import kotlin.math.roundToInt

/**
 * ShareExternalStoryActivity.kt presents a 20dp rounded Window Light modal card for sharing
 * or saving links sent from other apps.
 */
@AndroidEntryPoint
class ShareExternalStoryActivity : AppCompatActivity() {
    @Inject
    lateinit var storyApi: StoryApi

    @Inject
    lateinit var prefsRepo: PrefsRepo

    private var storyTitle: String? = null
    private var storyUrl: String? = null
    private var isSubmitting = false

    private lateinit var binding: ActivityShareExternalStoryBinding

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        applyTheme(prefsRepo.getSelectedTheme())
        binding = ActivityShareExternalStoryBinding.inflate(layoutInflater)
        applyView(binding)
        bindTheme()

        if (intent.action == Intent.ACTION_SEND && intent.type == "text/plain") {
            handleIntent()
        } else {
            finishWithToast("NewsBlur invalid intent action!")
        }
    }

    private fun bindTheme() {
        val theme = prefsRepo.getResolvedTheme(this)
        val density = resources.displayMetrics.density
        val borderColor = ReaderSheetPalette.borderArgb(theme)
        val primaryAction = ReaderSheetPalette.primaryActionArgb(theme)
        val textPrimary = ReaderSheetPalette.textPrimaryArgb(theme)

        binding.cardContainer.background =
            GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                cornerRadius = 20f * density
                setColor(ReaderSheetPalette.backgroundArgb(theme))
                setStroke((0.75f * density).roundToInt().coerceAtLeast(1), borderColor)
            }
        binding.cardContainer.clipToOutline = true
        binding.textTitle.setTextColor(textPrimary)
        NewsBlurBottomSheet.styleCloseButton(binding.btnClose, theme)

        binding.inputComment.setTextColor(textPrimary)
        binding.inputComment.setHintTextColor(ReaderSheetPalette.textTertiaryArgb(theme))
        binding.inputComment.background = NewsBlurBottomSheet.makeCardDrawable(this, theme, 13f)
        binding.inputComment.setOnFocusChangeListener { v, hasFocus ->
            v.background =
                NewsBlurBottomSheet.makeCardDrawable(
                    this,
                    theme,
                    13f,
                    if (hasFocus) primaryAction else borderColor,
                    if (hasFocus) 1.5f else 0.75f,
                )
        }

        binding.textShare.backgroundTintList = ColorStateList.valueOf(ReaderSheetPalette.cardBackgroundArgb(theme))
        binding.textShare.strokeColor = ColorStateList.valueOf(borderColor)
        binding.textShare.setTextColor(textPrimary)
        binding.textShare.rippleColor = ColorStateList.valueOf(ReaderSheetPalette.menuRowHighlightArgb(theme))

        binding.textSave.backgroundTintList = ColorStateList.valueOf(primaryAction)
        binding.textSave.setTextColor(Color.WHITE)

        binding.progressIndicator.setIndicatorColor(primaryAction)
    }

    private fun handleIntent() {
        storyTitle = intent.getStringExtra(Intent.EXTRA_SUBJECT)
        storyUrl = intent.getStringExtra(Intent.EXTRA_TEXT)

        if (!storyTitle.isNullOrEmpty() && !storyUrl.isNullOrEmpty()) {
            binding.textTitle.text = getString(R.string.share_save_newsblur, storyTitle)

            binding.btnClose.setOnClickListener { if (!isSubmitting) finish() }
            binding.scrim.setOnClickListener { if (!isSubmitting) finish() }
            binding.textShare.setOnClickListener { shareStory(binding.inputComment.text.toString()) }
            binding.textSave.setOnClickListener { saveStory() }
        } else {
            finishWithToast("NewsBlur story metadata unrecognized")
        }
    }

    private fun shareStory(comment: String) {
        lifecycleScope.executeAsyncTask(
            onPreExecute = {
                isSubmitting = true
                binding.btnClose.isEnabled = false
                binding.progressIndicator.setViewVisible()
                binding.containerButtons.setViewGone()
            },
            doInBackground = {
                storyApi.shareExternalStory(storyTitle!!, storyUrl!!, comment)
            },
            onPostExecute = { response ->
                if (!response.isError) {
                    finishWithToast("NewsBlur shared $storyTitle successfully!")
                } else {
                    finishWithToast("NewsBlur shared $storyTitle unsuccessfully!")
                }
            },
        )
    }

    private fun saveStory() {
        lifecycleScope.executeAsyncTask(
            onPreExecute = {
                isSubmitting = true
                binding.btnClose.isEnabled = false
                binding.progressIndicator.setViewVisible()
                binding.containerButtons.setViewGone()
            },
            doInBackground = {
                storyApi.saveExternalStory(storyTitle!!, storyUrl!!)
            },
            onPostExecute = { response ->
                if (!response.isError) {
                    finishWithToast("NewsBlur saved $storyTitle successfully!")
                } else {
                    finishWithToast("NewsBlur saved $storyTitle unsuccessfully!")
                }
            },
        )
    }

    private fun finishWithToast(message: String) {
        Toast.makeText(this, message, Toast.LENGTH_LONG).show()
        finish()
    }
}
