package com.newsblur.design

import com.newsblur.util.PrefConstants.ThemeValue

/**
 * Colors for the intelligence trainers (fragment/IntelTrainerSections.kt, view/TrainerCapsuleView.kt
 * and the AI filter card in fragment/AiClassifierSections.kt), one set per theme. The values follow
 * clients/ios/Classes/TrainerView.swift, TrainerCapsule.swift, TrainerWord.swift and
 * TrainerRegexInput.swift: Light and Sepia match iOS, Dark matches iOS Medium and Black matches
 * iOS Dark on a true black sheet. A new theme only needs a new branch in colors().
 */
object TrainerPalette {
    data class Colors(
        val sheetBackground: Int,
        val cardBackground: Int,
        val cardBorder: Int,
        val textPrimary: Int,
        val textSecondary: Int,
        val dragHandle: Int,
        // The colored "like" and "dislike" in the trainer's question.
        val questionLike: Int,
        val questionDislike: Int,
        // TrainerWord.swift: the story title's tappable words.
        val wordBackground: Int,
        val wordText: Int,
        // TrainerCapsule.swift: a classifier capsule without an opinion.
        val capsuleNeutral: Int,
        val capsuleNeutralText: Int,
        val capsuleNeutralLabel: Int,
        val capsuleNeutralIcon: Int,
        val capsuleDivider: Int,
        // The inline thumbs down buttons on a neutral capsule.
        val dislikeIcon: Int,
        val superDislikeIcon: Int,
        // TrainerRegexInput.swift: the Exact phrase | Regex segmented control.
        val segmentTrack: Int,
        val segmentSelected: Int,
        val segmentSelectedText: Int,
        val segmentText: Int,
        // TrainerCapsule.swift regexBody: a regex capsule without an opinion.
        val regexNeutral: Int,
        val regexText: Int,
        val fieldBackground: Int,
        val fieldBorder: Int,
        // TrainerAIPromptSection.swift costBackground: boxes set into a card, like the AI cost estimate.
        val insetBackground: Int,
        val clearIcon: Int,
        // ScopeToggleView.swift: the site, folder and global icons.
        val scopeInactive: Int,
        val scopeFeedActive: Int,
        // TrainerRegexInput.swift validation badges.
        val validBackground: Int,
        val validText: Int,
        val validBorder: Int,
        val noMatchBackground: Int,
        val noMatchText: Int,
        val noMatchBorder: Int,
        val errorBackground: Int,
        val errorText: Int,
        val errorBorder: Int,
        // Capsules with an opinion are the same in every theme.
        val capsuleLike: Int = 0xFF008000.toInt(),
        val capsuleDislike: Int = 0xFFFF3B30.toInt(),
        val capsuleSuperDislike: Int = 0xFF6B0001.toInt(),
        val capsuleActiveText: Int = 0xFFFFFFFF.toInt(),
        val capsuleActiveLabel: Int = 0xFFD9D9D9.toInt(),
        val regexAccent: Int = 0xFF7B68EE.toInt(),
        val regexNeutralIcon: Int = 0xFF7986CB.toInt(),
        // TrainerAIPromptSection.swift: the natural language sections' icons and CONTENT badge.
        val promptAccent: Int = 0xFF5A6BD9.toInt(),
        val scopeFolderActive: Int = 0xFF3B82F6.toInt(),
        val scopeGlobalActive: Int = 0xFF8B5CF6.toInt(),
        // fragment/TrainerHiddenTextSection.kt: a Hide Text capsule that's on, the dark gray of the
        // web's .NB-classifier-hidden_text.NB-classifier-like, and its dashed border as a regex.
        val hiddenTextOn: Int = 0xFF5F6359.toInt(),
        val hiddenTextOnBorder: Int = 0xFF3B3E37.toInt(),
        // The passages a typed pattern would remove, pink like a story change deletion.
        val hiddenTextPassage: Int = 0xFFF5C3C3.toInt(),
        val hiddenTextPassageText: Int = 0xFF333333.toInt(),
        // The note that a regex pattern only applies with Premium Pro, the web's amber.
        val hiddenTextProNote: Int = 0xFFB26B00.toInt(),
    )

    // TrainerPalette.kt aligns sheet, card, border, text, and grabber tokens with ReaderSheetPalette.kt (Window Light).
    private val light =
        Colors(
            sheetBackground = ReaderSheetPalette.backgroundArgb(ThemeValue.LIGHT),
            cardBackground = ReaderSheetPalette.cardBackgroundArgb(ThemeValue.LIGHT),
            cardBorder = ReaderSheetPalette.borderArgb(ThemeValue.LIGHT),
            textPrimary = ReaderSheetPalette.textPrimaryArgb(ThemeValue.LIGHT),
            textSecondary = ReaderSheetPalette.textSecondaryArgb(ThemeValue.LIGHT),
            dragHandle = ReaderSheetPalette.grabberArgb(ThemeValue.LIGHT),
            questionLike = 0xFF34C759.toInt(),
            questionDislike = 0xFFFF3B30.toInt(),
            wordBackground = ReaderSheetPalette.recessedArgb(ThemeValue.LIGHT),
            wordText = ReaderSheetPalette.textPrimaryArgb(ThemeValue.LIGHT),
            capsuleNeutral = 0xFFD8D8D8.toInt(),
            capsuleNeutralText = 0xFF333333.toInt(),
            capsuleNeutralLabel = 0xFF737373.toInt(),
            capsuleNeutralIcon = 0xFFFFFFFF.toInt(),
            capsuleDivider = 0xFFBBBBBB.toInt(),
            dislikeIcon = 0xFFA90103.toInt(),
            superDislikeIcon = 0xFF6B0001.toInt(),
            segmentTrack = ReaderSheetPalette.recessedArgb(ThemeValue.LIGHT),
            segmentSelected = ReaderSheetPalette.cardBackgroundArgb(ThemeValue.LIGHT),
            segmentSelectedText = ReaderSheetPalette.textPrimaryArgb(ThemeValue.LIGHT),
            segmentText = ReaderSheetPalette.textSecondaryArgb(ThemeValue.LIGHT),
            regexNeutral = 0xFFE8EAF6.toInt(),
            regexText = 0xFF333333.toInt(),
            fieldBackground = ReaderSheetPalette.cardBackgroundArgb(ThemeValue.LIGHT),
            fieldBorder = ReaderSheetPalette.borderArgb(ThemeValue.LIGHT),
            insetBackground = ReaderSheetPalette.recessedArgb(ThemeValue.LIGHT),
            clearIcon = ReaderSheetPalette.textTertiaryArgb(ThemeValue.LIGHT),
            scopeInactive = 0xFF8C8C8C.toInt(),
            scopeFeedActive = 0xFF595959.toInt(),
            validBackground = 0xFFE8F5E9.toInt(),
            validText = 0xFF2E7D32.toInt(),
            validBorder = 0xFFA5D6A7.toInt(),
            noMatchBackground = 0xFFF5F5F5.toInt(),
            noMatchText = 0xFF757575.toInt(),
            noMatchBorder = 0xFFE0E0E0.toInt(),
            errorBackground = 0xFFFFEBEE.toInt(),
            errorText = 0xFFC62828.toInt(),
            errorBorder = 0xFFEF9A9A.toInt(),
        )

    private val sepia =
        light.copy(
            sheetBackground = ReaderSheetPalette.backgroundArgb(ThemeValue.SEPIA),
            cardBackground = ReaderSheetPalette.cardBackgroundArgb(ThemeValue.SEPIA),
            cardBorder = ReaderSheetPalette.borderArgb(ThemeValue.SEPIA),
            textPrimary = ReaderSheetPalette.textPrimaryArgb(ThemeValue.SEPIA),
            textSecondary = ReaderSheetPalette.textSecondaryArgb(ThemeValue.SEPIA),
            dragHandle = ReaderSheetPalette.grabberArgb(ThemeValue.SEPIA),
            wordBackground = ReaderSheetPalette.recessedArgb(ThemeValue.SEPIA),
            wordText = ReaderSheetPalette.textPrimaryArgb(ThemeValue.SEPIA),
            capsuleNeutral = 0xFFD0C4B4.toInt(),
            capsuleNeutralText = ReaderSheetPalette.textPrimaryArgb(ThemeValue.SEPIA),
            capsuleNeutralLabel = ReaderSheetPalette.textSecondaryArgb(ThemeValue.SEPIA),
            capsuleDivider = 0xFFB0A090.toInt(),
            segmentTrack = ReaderSheetPalette.recessedArgb(ThemeValue.SEPIA),
            segmentSelected = ReaderSheetPalette.cardBackgroundArgb(ThemeValue.SEPIA),
            segmentSelectedText = ReaderSheetPalette.textPrimaryArgb(ThemeValue.SEPIA),
            segmentText = ReaderSheetPalette.textSecondaryArgb(ThemeValue.SEPIA),
            regexNeutral = 0xFFE8DFD0.toInt(),
            regexText = ReaderSheetPalette.textPrimaryArgb(ThemeValue.SEPIA),
            fieldBackground = ReaderSheetPalette.cardBackgroundArgb(ThemeValue.SEPIA),
            fieldBorder = ReaderSheetPalette.borderArgb(ThemeValue.SEPIA),
            insetBackground = ReaderSheetPalette.recessedArgb(ThemeValue.SEPIA),
            clearIcon = ReaderSheetPalette.textTertiaryArgb(ThemeValue.SEPIA),
        )

    private val dark =
        Colors(
            sheetBackground = ReaderSheetPalette.backgroundArgb(ThemeValue.DARK),
            cardBackground = ReaderSheetPalette.cardBackgroundArgb(ThemeValue.DARK),
            cardBorder = ReaderSheetPalette.borderArgb(ThemeValue.DARK),
            textPrimary = ReaderSheetPalette.textPrimaryArgb(ThemeValue.DARK),
            textSecondary = ReaderSheetPalette.textSecondaryArgb(ThemeValue.DARK),
            dragHandle = ReaderSheetPalette.grabberArgb(ThemeValue.DARK),
            questionLike = 0xFF30D158.toInt(),
            questionDislike = 0xFFFF453A.toInt(),
            wordBackground = 0xFF525358.toInt(),
            wordText = ReaderSheetPalette.textPrimaryArgb(ThemeValue.DARK),
            capsuleNeutral = 0xFF59595E.toInt(),
            capsuleNeutralText = ReaderSheetPalette.textPrimaryArgb(ThemeValue.DARK),
            capsuleNeutralLabel = ReaderSheetPalette.textSecondaryArgb(ThemeValue.DARK),
            capsuleNeutralIcon = 0xFFFFFFFF.toInt(),
            capsuleDivider = 0xFF777777.toInt(),
            dislikeIcon = 0xFFE87272.toInt(),
            superDislikeIcon = 0xFFFF6B6B.toInt(),
            segmentTrack = ReaderSheetPalette.recessedArgb(ThemeValue.DARK),
            segmentSelected = 0xFF4B4C52.toInt(),
            segmentSelectedText = ReaderSheetPalette.textPrimaryArgb(ThemeValue.DARK),
            segmentText = ReaderSheetPalette.textSecondaryArgb(ThemeValue.DARK),
            regexNeutral = 0xFF2A2C3E.toInt(),
            regexText = ReaderSheetPalette.textPrimaryArgb(ThemeValue.DARK),
            fieldBackground = ReaderSheetPalette.recessedArgb(ThemeValue.DARK),
            fieldBorder = ReaderSheetPalette.borderArgb(ThemeValue.DARK),
            insetBackground = ReaderSheetPalette.recessedArgb(ThemeValue.DARK),
            clearIcon = ReaderSheetPalette.textTertiaryArgb(ThemeValue.DARK),
            scopeInactive = 0xFF9A9A9A.toInt(),
            scopeFeedActive = ReaderSheetPalette.textPrimaryArgb(ThemeValue.DARK),
            validBackground = 0xFF1A2E1A.toInt(),
            validText = 0xFF7ECE72.toInt(),
            validBorder = 0xFF2E7D32.toInt(),
            noMatchBackground = ReaderSheetPalette.recessedArgb(ThemeValue.DARK),
            noMatchText = ReaderSheetPalette.textSecondaryArgb(ThemeValue.DARK),
            noMatchBorder = 0xFF48484A.toInt(),
            errorBackground = 0xFF2E1A1A.toInt(),
            errorText = 0xFFEF9A9A.toInt(),
            errorBorder = 0xFF6D3A3A.toInt(),
            capsuleDislike = 0xFFFF453A.toInt(),
            // An on capsule lighter than the off one's #595959, so the two stay apart on a dark sheet.
            hiddenTextOn = 0xFF777C70.toInt(),
            hiddenTextOnBorder = 0xFF50544B.toInt(),
            hiddenTextPassage = 0xFF5C2B2B.toInt(),
            hiddenTextPassageText = 0xFFE0E0E0.toInt(),
            hiddenTextProNote = 0xFFE09A3E.toInt(),
        )

    private val black =
        dark.copy(
            sheetBackground = ReaderSheetPalette.backgroundArgb(ThemeValue.BLACK),
            cardBackground = ReaderSheetPalette.cardBackgroundArgb(ThemeValue.BLACK),
            cardBorder = ReaderSheetPalette.borderArgb(ThemeValue.BLACK),
            textPrimary = ReaderSheetPalette.textPrimaryArgb(ThemeValue.BLACK),
            textSecondary = ReaderSheetPalette.textSecondaryArgb(ThemeValue.BLACK),
            dragHandle = ReaderSheetPalette.grabberArgb(ThemeValue.BLACK),
            wordBackground = 0xFF34343A.toInt(),
            wordText = ReaderSheetPalette.textPrimaryArgb(ThemeValue.BLACK),
            capsuleNeutral = 0xFF3E3E44.toInt(),
            capsuleNeutralText = ReaderSheetPalette.textPrimaryArgb(ThemeValue.BLACK),
            capsuleNeutralLabel = ReaderSheetPalette.textSecondaryArgb(ThemeValue.BLACK),
            segmentTrack = ReaderSheetPalette.recessedArgb(ThemeValue.BLACK),
            segmentSelected = 0xFF34343A.toInt(),
            segmentSelectedText = ReaderSheetPalette.textPrimaryArgb(ThemeValue.BLACK),
            segmentText = ReaderSheetPalette.textSecondaryArgb(ThemeValue.BLACK),
            fieldBackground = ReaderSheetPalette.recessedArgb(ThemeValue.BLACK),
            fieldBorder = ReaderSheetPalette.borderArgb(ThemeValue.BLACK),
            insetBackground = ReaderSheetPalette.recessedArgb(ThemeValue.BLACK),
            clearIcon = ReaderSheetPalette.textTertiaryArgb(ThemeValue.BLACK),
            noMatchBackground = ReaderSheetPalette.cardBackgroundArgb(ThemeValue.BLACK),
            noMatchText = ReaderSheetPalette.textSecondaryArgb(ThemeValue.BLACK),
            noMatchBorder = 0xFF3A3A3C.toInt(),
        )

    @JvmStatic
    fun colors(theme: ThemeValue): Colors =
        when (theme) {
            ThemeValue.SEPIA -> sepia
            ThemeValue.DARK -> dark
            ThemeValue.BLACK -> black
            else -> light
        }
}
