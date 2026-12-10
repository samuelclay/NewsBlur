package com.newsblur.fragment

import android.app.Dialog
import android.content.res.ColorStateList
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.view.animation.AnimationUtils
import android.widget.Toast
import androidx.core.view.isVisible
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import com.google.android.material.bottomsheet.BottomSheetDialogFragment
import com.newsblur.R
import com.newsblur.databinding.DialogStoryUserTagsBinding
import com.newsblur.databinding.RowSavedTagBinding
import com.newsblur.design.ReaderSheetPalette
import com.newsblur.domain.StarredCount
import com.newsblur.domain.Story
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.FeedSet
import com.newsblur.util.NewsBlurBottomSheet
import com.newsblur.util.TagsAdapter
import com.newsblur.util.UIUtils
import com.newsblur.viewModel.StoryUserTagsViewModel
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.launch
import javax.inject.Inject

/**
 * StoryUserTagsFragment.kt presents saved-story tags inside a half-height Window Light bottom sheet.
 */
@AndroidEntryPoint
class StoryUserTagsFragment :
    BottomSheetDialogFragment(),
    TagsAdapter.OnTagClickListener {
    @Inject
    lateinit var prefsRepo: PrefsRepo

    private lateinit var story: Story
    private lateinit var fs: FeedSet
    private var binding: DialogStoryUserTagsBinding? = null
    private lateinit var storyUserTagsViewModel: StoryUserTagsViewModel

    private lateinit var otherTagsAdapter: TagsAdapter
    private lateinit var savedTagsAdapter: TagsAdapter

    private val otherTags = HashMap<String, StarredCount>()
    private val savedTags = HashSet<StarredCount>()
    private val newTags = HashSet<StarredCount>()

    companion object {
        private const val SHEET_HEIGHT_FRACTION = 0.68f

        fun newInstance(
            story: Story,
            fs: FeedSet,
        ): StoryUserTagsFragment {
            val fragment = StoryUserTagsFragment()
            val args = Bundle()
            args.putSerializable("story", story)
            args.putSerializable("feed_set", fs)
            fragment.arguments = args
            return fragment
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        storyUserTagsViewModel = ViewModelProvider(this)[StoryUserTagsViewModel::class.java]
    }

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
        val contentBinding = DialogStoryUserTagsBinding.inflate(inflater, container, false)
        binding = contentBinding
        contentBinding.root.isNestedScrollingEnabled = true

        val textPrimary = ReaderSheetPalette.textPrimaryArgb(theme)
        val textSecondary = ReaderSheetPalette.textSecondaryArgb(theme)
        val textTertiary = ReaderSheetPalette.textTertiaryArgb(theme)
        val primaryAction = ReaderSheetPalette.primaryActionArgb(theme)
        val selectionAccent = ReaderSheetPalette.selectionAccentArgb(theme)

        contentBinding.textAddNewTag.setTextColor(selectionAccent)
        contentBinding.textSavedTags.setTextColor(textSecondary)
        contentBinding.textStoryTags.setTextColor(textSecondary)
        contentBinding.textOtherTags.setTextColor(textSecondary)
        contentBinding.inputTagName.setTextColor(textPrimary)
        contentBinding.inputTagName.setHintTextColor(textTertiary)
        contentBinding.inputTagName.background = NewsBlurBottomSheet.makeCardDrawable(requireContext(), theme, 11f)
        val padH = UIUtils.dp2px(requireContext(), 12)
        val padV = UIUtils.dp2px(requireContext(), 9)
        contentBinding.inputTagName.setPadding(padH, padV, padH, padV)
        contentBinding.inputTagName.setOnFocusChangeListener { v, hasFocus ->
            v.background =
                NewsBlurBottomSheet.makeCardDrawable(
                    requireContext(),
                    theme,
                    11f,
                    if (hasFocus) primaryAction else ReaderSheetPalette.borderArgb(theme),
                    if (hasFocus) 1.5f else 0.75f,
                )
        }
        contentBinding.icCreateTag.imageTintList = ColorStateList.valueOf(primaryAction)

        savedTagsAdapter = TagsAdapter(TagsAdapter.Type.SAVED, this)
        contentBinding.listSavedTags.adapter = savedTagsAdapter
        otherTagsAdapter = TagsAdapter(TagsAdapter.Type.OTHER, this)
        contentBinding.listOtherTags.adapter = otherTagsAdapter

        story = requireArguments().getSerializable("story") as Story
        fs = requireArguments().getSerializable("feed_set") as FeedSet

        contentBinding.textAddNewTag.setOnClickListener {
            if (contentBinding.containerAddTag.isVisible) {
                val fadeOutAnim = AnimationUtils.loadAnimation(requireContext(), R.anim.fade_out)
                contentBinding.containerAddTag.startAnimation(fadeOutAnim)
                contentBinding.containerAddTag.visibility = View.GONE
            } else {
                val fadeInAnim = AnimationUtils.loadAnimation(requireContext(), R.anim.fade_in)
                contentBinding.containerAddTag.startAnimation(fadeInAnim)
                contentBinding.containerAddTag.visibility = View.VISIBLE
            }
        }

        contentBinding.icCreateTag.setOnClickListener {
            if (contentBinding.inputTagName.text.isEmpty()) {
                Toast.makeText(requireContext(), R.string.add_tag_name, Toast.LENGTH_SHORT).show()
            } else {
                val sc = StarredCount()
                sc.tag = contentBinding.inputTagName.text.toString()
                sc.count = 1
                processNewTag(sc)
            }
        }

        story.tags.forEach {
            val rowSavedTag = inflater.inflate(R.layout.row_saved_tag, contentBinding.containerStoryTags, false)
            val viewBinding = RowSavedTagBinding.bind(rowSavedTag)
            viewBinding.containerRow.setBackgroundResource(android.R.color.transparent)
            viewBinding.rowSavedTagSum.visibility = View.GONE
            viewBinding.rowTagName.text = it
            contentBinding.containerStoryTags.addView(rowSavedTag)
        }

        if (story.tags.isEmpty()) {
            contentBinding.textStoryTags.visibility = View.GONE
            contentBinding.containerStoryTags.visibility = View.GONE
        }

        return NewsBlurBottomSheet.buildSheetContainer(
            context = requireContext(),
            title = getString(R.string.ui_e17c700c2575),
            theme = theme,
            onClose = { dismiss() },
            contentView = contentBinding.root,
            primaryLabel = getString(R.string.dialog_story_tags_save),
            onPrimary = {
                saveTags()
                dismiss()
            },
            secondaryLabel = getString(R.string.alert_dialog_cancel),
            onSecondary = { dismiss() },
            flexibleContent = true,
        )
    }

    override fun onViewCreated(
        view: View,
        savedInstanceState: Bundle?,
    ) {
        super.onViewCreated(view, savedInstanceState)
        viewLifecycleOwner.lifecycleScope.launch {
            viewLifecycleOwner.repeatOnLifecycle(Lifecycle.State.STARTED) {
                storyUserTagsViewModel.storyCounts.collect { setTags(it) }
            }
        }
    }

    override fun onDestroyView() {
        binding = null
        super.onDestroyView()
    }

    private fun processNewTag(newTag: StarredCount) {
        var foundExistingTag = false
        if (otherTags.contains(newTag.tag)) {
            val existingTag = otherTags[newTag.tag]!!
            otherTags.remove(existingTag.tag)
            existingTag.count += 1
            savedTags.add(existingTag)
            foundExistingTag = true
        }

        if (!foundExistingTag) {
            savedTags.forEach {
                if (it.tag == newTag.tag) {
                    foundExistingTag = true
                    return@forEach
                }
            }
        }

        if (!foundExistingTag) {
            newTags.add(newTag)
            savedTags.add(newTag)
        }

        updateListAdapters()
        binding?.inputTagName?.text?.clear()
    }

    private fun setTags(starredTags: List<StarredCount>) {
        otherTags.clear()
        starredTags.forEach { otherTags[it.tag] = it }

        savedTags.clear()
        story.userTags.forEach {
            if (otherTags.containsKey(it)) {
                savedTags.add(otherTags[it]!!)
                otherTags.remove(it)
            }
        }
        updateListAdapters()
    }

    override fun onTagClickListener(
        starredTag: StarredCount,
        type: TagsAdapter.Type,
    ) {
        if (type == TagsAdapter.Type.OTHER) {
            otherTags.remove(starredTag.tag)
            // tag story count increases because the story
            // supposedly will be saved with it
            starredTag.count += 1
            savedTags.add(starredTag)
        } else if (type == TagsAdapter.Type.SAVED) {
            savedTags.remove(starredTag)
            if (newTags.contains(starredTag)) {
                // discard newly created unsaved tags
                newTags.remove(starredTag)
            } else {
                // tag story count decreases because the story
                // supposedly won't be saved with it
                starredTag.count -= 1
                otherTags[starredTag.tag] = starredTag
            }
        }
        updateListAdapters()
    }

    private fun updateListAdapters() {
        val currentBinding = binding ?: return
        otherTagsAdapter.replaceAll(otherTags.values)
        savedTagsAdapter.replaceAll(savedTags)

        if (otherTags.isNotEmpty()) {
            currentBinding.textOtherTags.visibility = View.VISIBLE
            currentBinding.listOtherTags.visibility = View.VISIBLE
        } else {
            currentBinding.textOtherTags.visibility = View.GONE
            currentBinding.listOtherTags.visibility = View.GONE
        }

        if (savedTags.isNotEmpty()) {
            currentBinding.textSavedTags.visibility = View.VISIBLE
            currentBinding.listSavedTags.visibility = View.VISIBLE
        } else {
            currentBinding.textSavedTags.visibility = View.GONE
            currentBinding.listSavedTags.visibility = View.GONE
        }
    }

    private fun saveTags() {
        val savedTagList = savedTags.map { it.tag }
        storyUserTagsViewModel.saveTags(story, savedTagList)
    }
}
