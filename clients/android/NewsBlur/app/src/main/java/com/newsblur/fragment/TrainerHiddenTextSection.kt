package com.newsblur.fragment

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.text.Editable
import android.text.InputFilter
import android.text.InputType
import android.text.TextUtils
import android.text.TextWatcher
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.inputmethod.EditorInfo
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.core.content.res.ResourcesCompat
import androidx.core.view.isVisible
import androidx.fragment.app.Fragment
import androidx.lifecycle.lifecycleScope
import com.newsblur.R
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.design.TrainerPalette
import com.newsblur.domain.Classifier
import com.newsblur.domain.ClassifierScope
import com.newsblur.domain.Story
import com.newsblur.fragment.TrainerScores.TapStyle
import com.newsblur.network.StoryApi
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.view.TrainerCapsuleView
import com.newsblur.view.TrainerFlowLayout
import kotlin.math.roundToInt
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * The trainer's Hide Text section, after media/js/newsblur/reader/reader_classifier.js
 * make_hidden_text_section. Its patterns don't score stories: the server removes the text they
 * match from story bodies (apps/analyzer/hidden_text.py). Saved patterns are on or off capsules
 * with the usual scope toggles, the story trainer listing the ones this story matches first, and
 * the box below types a new one, as text with * wildcards or as a regex, previewing the passages it
 * would remove from this story. IntelTrainerSections.kt adds it after Story Text.
 *
 * Changes go straight into [classifier]. Call [commit] before Classifier.recordChanges: a typed
 * pattern is saved like the web saves its live pill.
 */
class TrainerHiddenTextSection(
    private val fragment: Fragment,
    private val card: LinearLayout,
    private val classifier: Classifier,
    // The classifier as the trainer opened it, from Classifier.snapshot.
    private val original: Classifier,
    // Null in the site trainer, which lists every pattern and has no story to preview.
    private val story: Story?,
    private val theme: ThemeValue,
    private val colors: TrainerPalette.Colors,
    private val scopePicker: TrainerScopePicker,
    // reader_classifier.js: Hide Text needs Premium Archive. Anyone with it can save a regex, but
    // apps/analyzer/hidden_text.py only applies regexes for Premium Pro.
    private val canHideText: Boolean,
    private val regexApplies: Boolean,
    private val storyApi: StoryApi,
    private val dbHelper: BlurDatabaseHelper,
) {
    private val context: Context = fragment.requireContext()
    private val density = context.resources.displayMetrics.density
    private val medium: Typeface? = ResourcesCompat.getFont(context, R.font.whitney_ssm_medium_bas)

    // Saved patterns this story matches, then the patterns added in this trainer.
    private val matching = flow()
    private val others = flow()
    private val matchingPatterns = LinkedHashSet<Pair<Int, String>>()

    // The story's text in the lines patterns match within (TrainerHiddenText.lines).
    private var lines: List<String> = emptyList()

    private val textSegment = TextView(context)
    private val regexSegment = TextView(context)
    private val helpButton = ImageView(context)
    private val textField = EditText(context)
    private val clearButton = ImageView(context)
    private val badges = TrainerFlowLayout(context)
    private val proNote = TextView(context)
    private val passages = LinearLayout(context)
    private val draft = TrainerCapsuleView(context)
    private var isRegex = false
    private var previewJob: Job? = null
    private var matchingJob: Job? = null

    private val pattern: String
        get() = textField.text.toString().trim()

    fun bind(draft: String?) {
        if (!canHideText) {
            card.addView(
                badge(context.getString(R.string.ai_scope_requires_archive), Badge.NO_MATCH),
                wrap(bottomMargin = dp(8)),
            )
        }
        card.addView(
            TextView(context).apply {
                setText(R.string.trainer_hide_text_explainer)
                typeface = medium
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 14f)
                setTextColor(colors.textSecondary)
            },
            matchWidth(),
        )
        card.addView(matching, matchWidth(topMargin = dp(10)))
        card.addView(others, matchWidth(topMargin = dp(8)))
        addInput()
        if (canHideText && draft != null) {
            textField.setText(draft)
            textField.setSelection(textField.length())
        }
        renderCapsules()
        renderInput()
        loadStoryLines()
    }

    /** Adds a typed pattern that isn't saved yet, since the web saves its live pill too. */
    fun commit() {
        addTypedPattern()
    }

    // Capsules

    private fun renderCapsules() {
        matching.removeAllViews()
        others.removeAllViews()
        val saved =
            classifier.hiddenTexts.keys.map { Classifier.HIDDEN_TEXT to it } +
                classifier.hiddenTextRegex.keys.map { Classifier.HIDDEN_TEXT_REGEX to it }
        matchingPatterns.filter { it in saved }.forEach { (type, pattern) -> matching.addView(capsule(type, pattern)) }
        // The rest group by scope like the web's make_scoped_groups: this site, its folder, then all sites.
        saved
            .filter { it !in matchingPatterns }
            .sortedBy { (type, pattern) -> SCOPE_ORDER.indexOf(TrainerScopePicker.kind(classifier.scope(type, pattern))) }
            .forEach { (type, pattern) -> others.addView(capsule(type, pattern)) }
        matching.isVisible = matching.childCount > 0
        others.isVisible = others.childCount > 0
    }

    private fun capsule(
        type: Int,
        pattern: String,
    ): TrainerCapsuleView {
        val capsule = TrainerCapsuleView(context)
        val scores = classifier.scores(type)

        fun render() {
            capsule.bind(
                TrainerCapsuleView.Model(
                    style = TrainerCapsuleView.Style.HIDE_TEXT,
                    level = TrainerScores.level(scores[pattern]),
                    label = context.getString(label(type == Classifier.HIDDEN_TEXT_REGEX)),
                    value = pattern,
                    scope = TrainerScopePicker.kind(classifier.scope(type, pattern)),
                    isFolderAvailable = scopePicker.isFolderAvailable,
                    isRegexPattern = type == Classifier.HIDDEN_TEXT_REGEX,
                ),
                colors,
            )
        }
        // A pattern is on or off: TOGGLE_LIKE turns it off with a removal, or back on.
        capsule.onTap = {
            val next = TrainerScores.afterTap(TapStyle.TOGGLE_LIKE, scores[pattern], original.scores(type)[pattern])
            TrainerScores.store(scores, pattern, next)
            render()
        }
        capsule.onScope = { kind ->
            scopePicker.request(kind) { scope ->
                classifier.setScope(type, pattern, scope)
                render()
            }
        }
        render()
        return capsule
    }

    // The story's text

    /**
     * Reads the story's lines for the preview: its body and, when the Text view was opened, the
     * article text. Saved patterns already removed their text from the body, so a story that lost
     * text is fetched again with that text marked, as reader_classifier.js handle_hidden_text_input does.
     */
    private fun loadStoryLines() {
        val story = story ?: return
        fragment.lifecycleScope.launch {
            val originalText = withContext(Dispatchers.IO) { dbHelper.getStoryText(story.storyHash) }
            useStoryText(story.content, originalText)
            if (!story.hasHiddenText) return@launch
            val revealed =
                withContext(Dispatchers.IO) {
                    storyApi.getStoryChanges(story.storyHash, showChanges = false, showHiddenText = true)
                }
            val content = revealed?.takeIf { !it.isError }?.story?.content ?: return@launch
            if (fragment.isAdded) useStoryText(content, originalText)
        }
    }

    private suspend fun useStoryText(
        content: String?,
        originalText: String?,
    ) {
        lines = withContext(Dispatchers.Default) { TrainerHiddenText.lines(content) + TrainerHiddenText.lines(originalText) }
        findMatchingPatterns()
        renderPreview()
    }

    /** Moves the saved patterns this story matches up with the ones added here. */
    private fun findMatchingPatterns() {
        val saved =
            classifier.hiddenTexts.keys.map { Classifier.HIDDEN_TEXT to it } +
                classifier.hiddenTextRegex.keys.map { Classifier.HIDDEN_TEXT_REGEX to it }
        if (saved.isEmpty()) return
        val lines = lines
        matchingJob?.cancel()
        matchingJob =
            fragment.lifecycleScope.launch {
                val matched =
                    withContext(Dispatchers.Default) {
                        saved.filter { (type, pattern) ->
                            val preview = TrainerHiddenText.preview(pattern, type == Classifier.HIDDEN_TEXT_REGEX, lines)
                            preview is TrainerHiddenText.Preview.Matches && preview.passages.isNotEmpty()
                        }
                    }
                // Patterns added while the search ran stay after the matched ones.
                val added = matchingPatterns.filter { it !in saved }
                matchingPatterns.clear()
                matchingPatterns.addAll(matched)
                matchingPatterns.addAll(added)
                renderCapsules()
            }
    }

    // The pattern box

    private fun addInput() {
        val toggleRow = LinearLayout(context)
        toggleRow.orientation = LinearLayout.HORIZONTAL
        toggleRow.gravity = Gravity.CENTER_VERTICAL
        val track = LinearLayout(context)
        track.orientation = LinearLayout.HORIZONTAL
        track.setPadding(dp(2), dp(2), dp(2), dp(2))
        track.background = rounded(colors.segmentTrack, dp(6).toFloat())
        listOf(textSegment to R.string.trainer_label_text, regexSegment to R.string.trainer_regex).forEach { (segment, text) ->
            segment.setText(text)
            segment.typeface = medium
            segment.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13f)
            segment.setPadding(dp(12), dp(5), dp(12), dp(5))
            segment.gravity = Gravity.CENTER
            track.addView(segment)
        }
        textSegment.setOnClickListener { setRegex(false) }
        regexSegment.setOnClickListener {
            // Like the web, the toggle still switches: the regex saves, and proNote says it won't apply.
            if (!regexApplies) Toast.makeText(context, R.string.trainer_regex_requires_pro, Toast.LENGTH_SHORT).show()
            setRegex(true)
        }
        toggleRow.addView(track)
        helpButton.setImageResource(R.drawable.ic_trainer_info)
        helpButton.imageTintList = ColorStateList.valueOf(colors.regexAccent)
        helpButton.contentDescription = context.getString(R.string.trainer_regex_help)
        helpButton.setPadding(dp(8), dp(8), dp(8), dp(8))
        helpButton.setOnClickListener { TrainerRegexHelp.show(context, theme, colors) }
        toggleRow.addView(helpButton, LinearLayout.LayoutParams(dp(38), dp(38)).apply { marginStart = dp(4) })
        card.addView(toggleRow, matchWidth(topMargin = dp(12)))

        val fieldRow = LinearLayout(context)
        fieldRow.orientation = LinearLayout.HORIZONTAL
        fieldRow.gravity = Gravity.CENTER_VERTICAL
        textField.background = rounded(colors.fieldBackground, dp(6).toFloat(), colors.fieldBorder)
        textField.setPadding(dp(10), dp(9), dp(10), dp(9))
        textField.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15f)
        textField.setTextColor(colors.textPrimary)
        textField.setHintTextColor(colors.textSecondary)
        textField.isSingleLine = true
        textField.imeOptions = EditorInfo.IME_ACTION_DONE
        textField.importantForAutofill = View.IMPORTANT_FOR_AUTOFILL_NO
        textField.inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
        // apps/analyzer/views.py save_classifier refuses longer patterns.
        textField.filters = arrayOf(InputFilter.LengthFilter(TrainerHiddenText.MAX_PATTERN_LENGTH))
        textField.addTextChangedListener(
            object : TextWatcher {
                override fun beforeTextChanged(
                    s: CharSequence?,
                    start: Int,
                    count: Int,
                    after: Int,
                ) = Unit

                override fun onTextChanged(
                    s: CharSequence?,
                    start: Int,
                    before: Int,
                    count: Int,
                ) = Unit

                override fun afterTextChanged(s: Editable?) = renderInput()
            },
        )
        fieldRow.addView(textField, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT).apply { weight = 1f })
        clearButton.setImageResource(R.drawable.ic_trainer_clear)
        clearButton.imageTintList = ColorStateList.valueOf(colors.clearIcon)
        clearButton.contentDescription = context.getString(R.string.trainer_clear_phrase)
        clearButton.setPadding(dp(7), dp(7), dp(7), dp(7))
        clearButton.setOnClickListener { textField.setText("") }
        fieldRow.addView(clearButton, LinearLayout.LayoutParams(dp(38), dp(38)).apply { marginStart = dp(4) })
        card.addView(fieldRow, matchWidth(topMargin = dp(8)))

        // Without Premium Archive the box stays visible but can't be typed in, like the web's disabled input.
        if (!canHideText) {
            listOf(textSegment, regexSegment, textField).forEach { it.isEnabled = false }
            fieldRow.alpha = 0.5f
            toggleRow.alpha = 0.5f
        }

        badges.horizontalSpacing = dp(6)
        badges.verticalSpacing = dp(6)
        card.addView(badges, matchWidth(topMargin = dp(8)))
        proNote.setText(R.string.trainer_hide_text_regex_pro_note)
        proNote.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12f)
        proNote.setTextColor(colors.hiddenTextProNote)
        proNote.typeface = medium
        card.addView(proNote, matchWidth(topMargin = dp(4)))
        passages.orientation = LinearLayout.VERTICAL
        card.addView(passages, matchWidth(topMargin = dp(6)))

        draft.onTap = {
            if (addTypedPattern()) {
                textField.setText("")
                renderCapsules()
            }
        }
        card.addView(draft, wrap(topMargin = dp(8)))
    }

    private fun setRegex(regex: Boolean) {
        isRegex = regex
        renderInput()
    }

    private fun patternType(): Int = if (isRegex) Classifier.HIDDEN_TEXT_REGEX else Classifier.HIDDEN_TEXT

    /** Turns the typed pattern on, unless it's already listed or the server would refuse it. */
    private fun addTypedPattern(): Boolean {
        val pattern = pattern
        val type = patternType()
        if (pattern.isEmpty() || !canHideText || classifier.scores(type).containsKey(pattern)) return false
        if (TrainerHiddenText.compile(pattern, isRegex) == null) return false
        TrainerScores.store(classifier.scores(type), pattern, Classifier.LIKE)
        matchingPatterns.add(type to pattern)
        return true
    }

    private fun renderInput() {
        styleSegment(textSegment, selected = !isRegex, selectedFill = colors.segmentSelected, selectedText = colors.segmentSelectedText)
        styleSegment(regexSegment, selected = isRegex, selectedFill = colors.regexAccent, selectedText = colors.capsuleActiveText)
        helpButton.isVisible = isRegex
        textField.typeface = if (isRegex) Typeface.MONOSPACE else medium
        textField.hint =
            if (isRegex) {
                context.getString(R.string.trainer_regex_example, "^Sponsored by .*")
            } else {
                context.getString(R.string.trainer_hide_text_hint)
            }
        clearButton.isVisible = textField.text.isNotEmpty()
        val pattern = pattern
        // A typed pattern that's already listed has its own capsule, as on the web.
        draft.isVisible = pattern.isNotEmpty() && !classifier.scores(patternType()).containsKey(pattern)
        if (draft.isVisible) {
            draft.bind(
                TrainerCapsuleView.Model(
                    style = TrainerCapsuleView.Style.HIDE_TEXT,
                    level = TrainerScores.Level.LIKE,
                    label = context.getString(label(isRegex)),
                    value = pattern,
                    isDraft = true,
                    isRegexPattern = isRegex,
                ),
                colors,
            )
            draft.alpha = if (TrainerHiddenText.compile(pattern, isRegex) != null) 1f else 0.5f
        }
        renderPreview()
    }

    /**
     * reader_classifier.js update_hidden_text_classifier: how many passages the typed pattern
     * hides in this story and the first three of them, or why it can't be used. Found once typing
     * pauses, off the main thread.
     */
    private fun renderPreview() {
        previewJob?.cancel()
        badges.removeAllViews()
        passages.removeAllViews()
        val pattern = pattern
        badges.isVisible = pattern.isNotEmpty()
        passages.isVisible = false
        proNote.isVisible = false
        if (pattern.isEmpty()) return
        if (TrainerHiddenText.compile(pattern, isRegex) == null) {
            badges.addView(badge(invalidMessage(pattern), Badge.ERROR))
            return
        }
        // reader_classifier.js: the server saves this regex but only applies it for Premium Pro.
        proNote.isVisible = isRegex && !regexApplies
        // The site trainer has no story to preview against.
        if (story == null) return
        val isRegex = isRegex
        val lines = lines
        previewJob =
            fragment.lifecycleScope.launch {
                delay(PREVIEW_DEBOUNCE_MILLIS)
                val preview = withContext(Dispatchers.Default) { TrainerHiddenText.preview(pattern, isRegex, lines) }
                when (preview) {
                    is TrainerHiddenText.Preview.Matches ->
                        if (preview.passages.isEmpty()) {
                            badges.addView(badge(context.getString(R.string.trainer_hide_text_no_match), Badge.NO_MATCH))
                        } else {
                            val count = preview.passages.size
                            val text = context.resources.getQuantityString(R.plurals.trainer_hide_text_matches, count, count)
                            badges.addView(badge(text, Badge.VALID))
                            preview.passages.take(MAX_PREVIEW_PASSAGES).forEach { text ->
                                passages.addView(passage(text), matchWidth(topMargin = dp(4)))
                            }
                            passages.isVisible = true
                        }
                    TrainerHiddenText.Preview.TimedOut ->
                        badges.addView(badge(context.getString(R.string.trainer_regex_not_checked), Badge.NO_MATCH))
                    TrainerHiddenText.Preview.Invalid ->
                        badges.addView(badge(invalidMessage(pattern), Badge.ERROR))
                }
            }
    }

    private fun invalidMessage(pattern: String): String {
        if (!isRegex) return context.getString(R.string.trainer_hide_text_wildcard_only)
        val message =
            (TrainerPhrase.checkRegex(pattern) as? TrainerPhrase.RegexCheck.Invalid)
                ?.message
                ?.takeIf { it.isNotEmpty() }
                ?: context.getString(R.string.trainer_regex_invalid_pattern)
        return context.getString(R.string.trainer_regex_invalid, message)
    }

    private fun label(isRegex: Boolean): Int = if (isRegex) R.string.trainer_label_hide_text_regex else R.string.trainer_label_hide_text

    // Views

    /** A passage the typed pattern removes, pink like a story change deletion and never struck through. */
    private fun passage(text: String): TextView =
        TextView(context).apply {
            this.text = text.trim()
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 12f)
            setTextColor(colors.hiddenTextPassageText)
            maxLines = 1
            ellipsize = TextUtils.TruncateAt.END
            setPadding(dp(6), dp(2), dp(6), dp(2))
            background = rounded(colors.hiddenTextPassage, dp(3).toFloat())
        }

    private enum class Badge { VALID, NO_MATCH, ERROR }

    // TrainerPhraseInput.kt's validation badges.
    private fun badge(
        text: String,
        style: Badge,
    ): TextView {
        val (fill, textColor, border) =
            when (style) {
                Badge.VALID -> Triple(colors.validBackground, colors.validText, colors.validBorder)
                Badge.NO_MATCH -> Triple(colors.noMatchBackground, colors.noMatchText, colors.noMatchBorder)
                Badge.ERROR -> Triple(colors.errorBackground, colors.errorText, colors.errorBorder)
            }
        return TextView(context).apply {
            this.text = text
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 12f)
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(textColor)
            setPadding(dp(9), dp(2), dp(9), dp(3))
            background = rounded(fill, dp(10).toFloat(), border)
        }
    }

    private fun styleSegment(
        segment: TextView,
        selected: Boolean,
        selectedFill: Int,
        selectedText: Int,
    ) {
        segment.background = if (selected) rounded(selectedFill, dp(4).toFloat()) else null
        segment.setTextColor(if (selected) selectedText else colors.segmentText)
        segment.isSelected = selected
    }

    private fun flow() =
        TrainerFlowLayout(context).apply {
            horizontalSpacing = dp(6)
            verticalSpacing = dp(8)
        }

    private fun rounded(
        fill: Int,
        radius: Float,
        stroke: Int? = null,
    ) = GradientDrawable().apply {
        shape = GradientDrawable.RECTANGLE
        cornerRadius = radius
        setColor(fill)
        if (stroke != null) setStroke(dp(1), stroke)
    }

    private fun matchWidth(topMargin: Int = 0) =
        LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
            this.topMargin = topMargin
        }

    private fun wrap(
        topMargin: Int = 0,
        bottomMargin: Int = 0,
    ) = LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
        this.topMargin = topMargin
        this.bottomMargin = bottomMargin
    }

    private fun dp(value: Int): Int = (value * density).roundToInt()

    private companion object {
        const val PREVIEW_DEBOUNCE_MILLIS = 250L

        // reader_classifier.js shows up to three passages under the box.
        const val MAX_PREVIEW_PASSAGES = 3
        val SCOPE_ORDER = listOf(ClassifierScope.FEED, ClassifierScope.FOLDER, ClassifierScope.GLOBAL)
    }
}
