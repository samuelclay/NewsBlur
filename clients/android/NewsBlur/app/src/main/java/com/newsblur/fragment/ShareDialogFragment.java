package com.newsblur.fragment;

import android.annotation.SuppressLint;
import android.app.Dialog;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Outline;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.InsetDrawable;
import android.graphics.drawable.LayerDrawable;
import android.graphics.drawable.RippleDrawable;
import android.os.Bundle;
import android.text.Editable;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.LayoutInflater;
import android.view.Menu;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewOutlineProvider;
import android.view.Window;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.ImageButton;
import android.widget.ImageView;
import android.widget.Toast;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.appcompat.widget.PopupMenu;
import androidx.core.content.ContextCompat;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.fragment.app.DialogFragment;
import androidx.lifecycle.ViewModelProvider;
import android.transition.TransitionManager;

import com.newsblur.R;
import com.newsblur.database.BlurDatabaseHelper;
import com.newsblur.databinding.FragmentShareDialogSheetBinding;
import com.newsblur.design.ReaderSheetPalette;
import com.newsblur.domain.Comment;
import com.newsblur.domain.Story;
import com.newsblur.domain.UserDetails;
import com.newsblur.preference.PrefsRepo;
import com.newsblur.util.NewsBlurBottomSheet;
import com.newsblur.util.PrefConstants;
import com.newsblur.util.ShareQuoteHelper;
import com.newsblur.viewModel.ShareDialogViewModel;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import javax.inject.Inject;

import dagger.hilt.android.AndroidEntryPoint;
import kotlin.Pair;

/**
 * ShareDialogFragment.java implements the S10-style undimmed, non-blocking story share composer:
 * a floating bottom-right corner slide-over card on tablets (>= 600dp) and a compact expandable
 * undimmed bottom sheet on phones (< 600dp), leaving the live story visible and scrollable behind it.
 */
@AndroidEntryPoint
public class ShareDialogFragment extends DialogFragment {

    public static final String TAG = "share_dialog";

    private static final String STORY = "story";
    private static final String SOURCE_USER_ID = "sourceUserId";
    private static final String INITIAL_QUOTE = "initialQuote";
    private static final String HIGHLIGHTS = "highlights";
    private static final String STATE_QUOTE = "state_quote";
    private static final String STATE_EXPANDED = "state_expanded";
    private static final String STATE_HIGHLIGHTS = "state_highlights";

    private static final int TABLET_MIN_SMALLEST_WIDTH_DP = 600;
    private static final float TABLET_CARD_WIDTH_DP = 360f;
    private static final float TABLET_EDGE_MARGIN_DP = 16f;
    private static final float SHADOW_BUFFER_DP = 12f;
    private static final float TABLET_CORNER_RADIUS_DP = 18f;
    private static final float PHONE_TOP_CORNER_RADIUS_DP = 20f;
    private static final float PHONE_COMPACT_INPUT_DP = 76f;
    private static final float PHONE_EXPANDED_INPUT_DP = 180f;
    private static final float TABLET_INPUT_DP = 104f;
    private static final int QUOTE_PREVIEW_MAX_CHARS = 64;

    @Inject
    BlurDatabaseHelper dbHelper;

    @Inject
    PrefsRepo prefsRepo;

    private Story story;
    private Comment previousComment;
    private String sourceUserId;
    private boolean hasBeenShared;
    private String currentQuote = "";
    private boolean isExpanded = false;
    private final ArrayList<String> highlights = new ArrayList<>();
    private int navBarBottomInsetPx = 0;

    private ShareDialogViewModel viewModel;
    private FragmentShareDialogSheetBinding binding;

    public static ShareDialogFragment newInstance(final Story story, final String sourceUserId) {
        ArrayList<String> initialHighlights = new ArrayList<>();
        if (story != null && story.highlights != null) {
            initialHighlights.addAll(Arrays.asList(story.highlights));
        }
        return newInstance(story, sourceUserId, null, initialHighlights);
    }

    public static ShareDialogFragment newInstance(
            final Story story,
            @Nullable final String sourceUserId,
            @Nullable final String initialQuote,
            @Nullable final ArrayList<String> highlights
    ) {
        ShareDialogFragment frag = new ShareDialogFragment();
        Bundle args = new Bundle();
        args.putSerializable(STORY, story);
        args.putString(SOURCE_USER_ID, sourceUserId);
        if (initialQuote != null) {
            args.putString(INITIAL_QUOTE, initialQuote);
        }
        if (highlights != null) {
            args.putStringArrayList(HIGHLIGHTS, new ArrayList<>(highlights));
        }
        frag.setArguments(args);
        return frag;
    }

    public boolean isForStory(@Nullable String storyHash) {
        return story != null && !TextUtils.isEmpty(storyHash) && TextUtils.equals(story.storyHash, storyHash);
    }

    public void setQuote(@Nullable String quote) {
        currentQuote = quote == null ? "" : quote.trim();
        if (binding != null) {
            bindQuoteCard();
            updatePrimaryButtonText();
        }
    }

    public void updateHighlights(@Nullable List<String> updatedHighlights) {
        highlights.clear();
        if (updatedHighlights != null) {
            for (String h : updatedHighlights) {
                if (h != null && !h.trim().isEmpty()) {
                    highlights.add(h.trim());
                }
            }
        }
    }

    @Override
    public void onCreate(@Nullable Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        viewModel = new ViewModelProvider(this).get(ShareDialogViewModel.class);
    }

    @NonNull
    @Override
    public Dialog onCreateDialog(@Nullable Bundle savedInstanceState) {
        Dialog dialog = new Dialog(requireContext(), R.style.ThemeOverlay_NewsBlur_FloatingShareDialog);
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        // Keeping outside touches from dismissing lets the reader scroll and select text behind the composer.
        dialog.setCanceledOnTouchOutside(false);
        Window window = dialog.getWindow();
        if (window != null) {
            window.clearFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
            window.setDimAmount(0f);
            window.addFlags(WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL);
            window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
            window.setSoftInputMode(
                    WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE
                            | WindowManager.LayoutParams.SOFT_INPUT_STATE_UNCHANGED
            );
        }
        return dialog;
    }

    @Override
    public void onStart() {
        super.onStart();
        configureWindowGeometry();
    }

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater inflater, @Nullable ViewGroup container, @Nullable Bundle savedInstanceState) {
        binding = FragmentShareDialogSheetBinding.inflate(inflater, container, false);
        return binding.getRoot();
    }

    @Override
    public void onViewCreated(@NonNull View view, @Nullable Bundle savedInstanceState) {
        super.onViewCreated(view, savedInstanceState);
        Bundle args = getArguments();
        story = args != null ? (Story) args.getSerializable(STORY) : null;
        if (story == null) {
            dismissAllowingStateLoss();
            return;
        }

        UserDetails user = prefsRepo.getUserDetails();
        sourceUserId = args.getString(SOURCE_USER_ID);
        String initialQuoteArg = args.getString(INITIAL_QUOTE);

        if (savedInstanceState != null) {
            currentQuote = savedInstanceState.getString(STATE_QUOTE, "");
            isExpanded = savedInstanceState.getBoolean(STATE_EXPANDED, false);
            updateHighlights(savedInstanceState.getStringArrayList(STATE_HIGHLIGHTS));
        } else {
            ArrayList<String> argHighlights = args.getStringArrayList(HIGHLIGHTS);
            if (argHighlights != null) {
                updateHighlights(argHighlights);
            } else if (story.highlights != null) {
                updateHighlights(Arrays.asList(story.highlights));
            }
        }

        hasBeenShared = false;
        if (story.sharedUserIds != null && user != null) {
            for (String sharedUserId : story.sharedUserIds) {
                if (TextUtils.equals(user.id, sharedUserId)) {
                    hasBeenShared = true;
                    break;
                }
            }
        }

        if (hasBeenShared && user != null) {
            previousComment = dbHelper.getComment(story.id, user.id);
        }

        if (savedInstanceState == null) {
            String existingQuote = "";
            String existingComment = "";
            if (hasBeenShared && previousComment != null && !TextUtils.isEmpty(previousComment.commentText)) {
                Pair<String, String> extracted = ShareQuoteHelper.extractQuoteAndComment(previousComment.commentText);
                existingQuote = extracted.getFirst();
                existingComment = ShareQuoteHelper.plainCommentForEditing(extracted.getSecond());
            }
            if (!TextUtils.isEmpty(initialQuoteArg)) {
                currentQuote = initialQuoteArg.trim();
            } else {
                currentQuote = existingQuote;
            }
            if (!TextUtils.isEmpty(existingComment)) {
                binding.commentField.setText(existingComment);
                binding.commentField.setSelection(existingComment.length());
            }
        }

        ViewCompat.setOnApplyWindowInsetsListener(binding.shareSheetRoot, (v, insets) -> {
            navBarBottomInsetPx = insets.getInsets(WindowInsetsCompat.Type.navigationBars()).bottom;
            applyContainerInsetsAndCardSizing();
            return insets;
        });

        bindTheme();
        applyContainerInsetsAndCardSizing();
        applyExpandedState(false);
        bindQuoteCard();

        binding.secondaryButton.setVisibility(hasBeenShared ? View.VISIBLE : View.GONE);
        updatePrimaryButtonText();

        binding.sheetCloseButton.setOnClickListener(v -> dismiss());
        binding.sheetExpandButton.setOnClickListener(v -> toggleExpanded());
        binding.quoteRemoveButton.setOnClickListener(v -> setQuote(""));
        binding.quoteButton.setOnClickListener(v -> handleQuoteButtonTap());

        binding.primaryButton.setOnClickListener(v -> {
            String shareComment = binding.commentField.getText() != null
                    ? binding.commentField.getText().toString()
                    : "";
            viewModel.shareStory(requireContext(), story, shareComment, sourceUserId, currentQuote);
            dismiss();
        });
        binding.secondaryButton.setOnClickListener(v -> {
            if (hasBeenShared) {
                viewModel.unshareStory(requireContext(), story);
            }
            dismiss();
        });

        binding.commentField.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {}

            @Override
            public void onTextChanged(CharSequence s, int start, int before, int count) {
                updatePrimaryButtonText();
            }

            @Override
            public void afterTextChanged(Editable s) {}
        });

        if (!isTablet()) {
            installPhoneDragGestures();
        }
    }

    @Override
    public void onSaveInstanceState(@NonNull Bundle outState) {
        super.onSaveInstanceState(outState);
        outState.putString(STATE_QUOTE, currentQuote);
        outState.putBoolean(STATE_EXPANDED, isExpanded);
        outState.putStringArrayList(STATE_HIGHLIGHTS, new ArrayList<>(highlights));
    }

    private boolean isTablet() {
        return getResources().getConfiguration().smallestScreenWidthDp >= TABLET_MIN_SMALLEST_WIDTH_DP;
    }

    private void configureWindowGeometry() {
        Dialog dialog = getDialog();
        if (dialog == null) return;
        Window window = dialog.getWindow();
        if (window == null) return;

        window.clearFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
        window.setDimAmount(0f);
        window.addFlags(WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL);
        window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
        window.getDecorView().setPadding(0, 0, 0, 0);
        window.setSoftInputMode(
                WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE
                        | WindowManager.LayoutParams.SOFT_INPUT_STATE_UNCHANGED
        );

        WindowManager.LayoutParams lp = window.getAttributes();
        if (isTablet()) {
            lp.gravity = Gravity.BOTTOM | Gravity.END;
            lp.width = dp(TABLET_CARD_WIDTH_DP + SHADOW_BUFFER_DP + TABLET_EDGE_MARGIN_DP);
            lp.height = WindowManager.LayoutParams.WRAP_CONTENT;
        } else {
            lp.gravity = Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL;
            lp.width = WindowManager.LayoutParams.MATCH_PARENT;
            lp.height = WindowManager.LayoutParams.WRAP_CONTENT;
        }
        window.setAttributes(lp);
    }

    private void applyContainerInsetsAndCardSizing() {
        if (binding == null) return;
        boolean tablet = isTablet();
        if (tablet) {
            binding.shareSheetRoot.setPaddingRelative(
                    dp(SHADOW_BUFFER_DP),
                    dp(SHADOW_BUFFER_DP),
                    dp(TABLET_EDGE_MARGIN_DP),
                    dp(TABLET_EDGE_MARGIN_DP) + navBarBottomInsetPx
            );
            FrameLayout.LayoutParams cardLp = (FrameLayout.LayoutParams) binding.shareSheetCard.getLayoutParams();
            cardLp.width = dp(TABLET_CARD_WIDTH_DP);
            cardLp.gravity = Gravity.BOTTOM | Gravity.END;
            binding.shareSheetCard.setLayoutParams(cardLp);
            binding.shareSheetCard.setPadding(0, dp(6f), 0, dp(14f));
            binding.sheetDragHandle.setVisibility(View.GONE);
            binding.sheetExpandButton.setVisibility(View.GONE);
        } else {
            binding.shareSheetRoot.setPaddingRelative(0, dp(SHADOW_BUFFER_DP), 0, 0);
            FrameLayout.LayoutParams cardLp = (FrameLayout.LayoutParams) binding.shareSheetCard.getLayoutParams();
            cardLp.width = ViewGroup.LayoutParams.MATCH_PARENT;
            cardLp.gravity = Gravity.BOTTOM;
            binding.shareSheetCard.setLayoutParams(cardLp);
            binding.shareSheetCard.setPadding(0, dp(8f), 0, dp(14f) + navBarBottomInsetPx);
            binding.sheetDragHandle.setVisibility(View.VISIBLE);
            binding.sheetExpandButton.setVisibility(View.VISIBLE);
        }
    }

    private void toggleExpanded() {
        isExpanded = !isExpanded;
        applyExpandedState(true);
    }

    private void applyExpandedState(boolean animate) {
        if (binding == null) return;
        if (animate) {
            TransitionManager.beginDelayedTransition(binding.shareSheetCard);
        }
        ViewGroup.LayoutParams inputLp = binding.commentField.getLayoutParams();
        if (isTablet()) {
            inputLp.height = dp(TABLET_INPUT_DP);
            binding.commentField.setMinLines(4);
            binding.commentField.setMaxLines(8);
            binding.quoteText.setMaxLines(3);
        } else if (isExpanded) {
            inputLp.height = dp(PHONE_EXPANDED_INPUT_DP);
            binding.commentField.setMinLines(6);
            binding.commentField.setMaxLines(12);
            binding.quoteText.setMaxLines(3);
        } else {
            inputLp.height = dp(PHONE_COMPACT_INPUT_DP);
            binding.commentField.setMinLines(2);
            binding.commentField.setMaxLines(4);
            binding.quoteText.setMaxLines(2);
        }
        binding.commentField.setLayoutParams(inputLp);

        if (!isTablet()) {
            float targetRotation = isExpanded ? 180f : 0f;
            if (animate) {
                binding.sheetExpandButton.animate().rotation(targetRotation).setDuration(180L).start();
            } else {
                binding.sheetExpandButton.setRotation(targetRotation);
            }
            binding.sheetExpandButton.setContentDescription(
                    getString(isExpanded ? R.string.share_compact : R.string.share_expand)
            );
        }
    }

    @SuppressLint("ClickableViewAccessibility")
    private void installPhoneDragGestures() {
        View.OnTouchListener dragListener = new View.OnTouchListener() {
            private float downY;
            private boolean moved;

            @Override
            public boolean onTouch(View v, MotionEvent event) {
                switch (event.getActionMasked()) {
                    case MotionEvent.ACTION_DOWN:
                        downY = event.getRawY();
                        moved = false;
                        return true;
                    case MotionEvent.ACTION_MOVE:
                        if (Math.abs(event.getRawY() - downY) > dp(10f)) {
                            moved = true;
                        }
                        return true;
                    case MotionEvent.ACTION_UP:
                        float dy = event.getRawY() - downY;
                        if (!moved) {
                            toggleExpanded();
                        } else if (dy < -dp(24f) && !isExpanded) {
                            isExpanded = true;
                            applyExpandedState(true);
                        } else if (dy > dp(24f) && isExpanded) {
                            isExpanded = false;
                            applyExpandedState(true);
                        } else if (dy > dp(56f) && !isExpanded) {
                            dismiss();
                        }
                        return true;
                    default:
                        return false;
                }
            }
        };
        binding.sheetDragHandle.setOnTouchListener(dragListener);
        binding.sheetTitle.setOnTouchListener(dragListener);
    }

    private void handleQuoteButtonTap() {
        if (highlights.isEmpty()) {
            Toast.makeText(requireContext(), R.string.share_quote_empty_hint, Toast.LENGTH_SHORT).show();
            return;
        }
        if (highlights.size() == 1) {
            setQuote(highlights.get(0));
            return;
        }
        PopupMenu popup = new PopupMenu(binding.quoteButton.getContext(), binding.quoteButton);
        Menu menu = popup.getMenu();
        for (int i = 0; i < highlights.size(); i++) {
            menu.add(Menu.NONE, i, i, formatHighlightMenuPreview(highlights.get(i)));
        }
        popup.setOnMenuItemClickListener(item -> {
            int idx = item.getItemId();
            if (idx >= 0 && idx < highlights.size()) {
                setQuote(highlights.get(idx));
                return true;
            }
            return false;
        });
        popup.show();
    }

    private String formatHighlightMenuPreview(String highlight) {
        String normalized = highlight.replaceAll("\\s+", " ").trim();
        if (normalized.length() > QUOTE_PREVIEW_MAX_CHARS) {
            normalized = normalized.substring(0, QUOTE_PREVIEW_MAX_CHARS - 1).trim() + "\u2026";
        }
        return "\u201C" + normalized + "\u201D";
    }

    private void bindQuoteCard() {
        if (binding == null) return;
        boolean hasQuote = !TextUtils.isEmpty(currentQuote);
        binding.quoteCard.setVisibility(hasQuote ? View.VISIBLE : View.GONE);
        if (hasQuote) {
            binding.quoteText.setText(currentQuote);
        }
    }

    private void bindTheme() {
        PrefConstants.ThemeValue theme = prefsRepo.getResolvedTheme(requireContext());
        int sheetBackgroundColor = ReaderSheetPalette.backgroundArgb(theme);
        int borderColor = ReaderSheetPalette.borderArgb(theme);
        int cardBackgroundColor = ReaderSheetPalette.cardBackgroundArgb(theme);
        int textPrimaryColor = ReaderSheetPalette.textPrimaryArgb(theme);
        int textSecondaryColor = ReaderSheetPalette.textSecondaryArgb(theme);
        int textTertiaryColor = ReaderSheetPalette.textTertiaryArgb(theme);
        int grabberColor = ReaderSheetPalette.grabberArgb(theme);
        int primaryActionColor = ReaderSheetPalette.primaryActionArgb(theme);
        int rippleColor = ReaderSheetPalette.menuRowHighlightArgb(theme);
        int chipColor = ReaderSheetPalette.chipArgb(theme);
        int quoteBgColor = ReaderSheetPalette.quoteBackgroundArgb(theme);
        int quoteAccentColor = ReaderSheetPalette.quoteAccentArgb(theme);
        int quoteTextColor = ReaderSheetPalette.quoteTextArgb(theme);

        // ShareDialogFragment.java applies Window Light tokens across Light, Sepia, Dark, and Black.
        if (isTablet()) {
            binding.shareSheetCard.setBackground(
                    makeStrokedRoundedRect(sheetBackgroundColor, borderColor, TABLET_CORNER_RADIUS_DP, 1f)
            );
            binding.shareSheetCard.setOutlineProvider(ViewOutlineProvider.BACKGROUND);
            binding.shareSheetCard.setClipToOutline(true);
        } else {
            float topRadiusPx = PHONE_TOP_CORNER_RADIUS_DP * getResources().getDisplayMetrics().density;
            int topRadiusInt = Math.round(topRadiusPx);
            binding.shareSheetCard.setBackground(makeTopBorderedSheetDrawable(sheetBackgroundColor, borderColor, topRadiusPx));
            binding.shareSheetCard.setOutlineProvider(new ViewOutlineProvider() {
                @Override
                public void getOutline(View view, Outline outline) {
                    outline.setRoundRect(0, 0, view.getWidth(), view.getHeight() + topRadiusInt, topRadiusPx);
                }
            });
            binding.shareSheetCard.setClipToOutline(true);
        }

        binding.sheetDragHandle.setBackground(makeRoundedRect(grabberColor, 2f));
        binding.sheetTitle.setTextColor(textPrimaryColor);
        NewsBlurBottomSheet.styleCloseButton(binding.sheetCloseButton, theme);
        styleHeaderIconButton(binding.sheetExpandButton, R.drawable.ic_share_chevron_up, theme);

        // Single-quote card: square left edge + straight 3dp accent bar (never curved) + softly rounded right corners.
        GradientDrawable quoteSurface = new GradientDrawable();
        quoteSurface.setShape(GradientDrawable.RECTANGLE);
        float rightRadiusPx = 8f * getResources().getDisplayMetrics().density;
        quoteSurface.setCornerRadii(new float[]{0f, 0f, rightRadiusPx, rightRadiusPx, rightRadiusPx, rightRadiusPx, 0f, 0f});
        quoteSurface.setColor(quoteBgColor);
        binding.quoteCard.setBackground(quoteSurface);
        binding.quoteAccentBar.setBackgroundColor(quoteAccentColor);
        binding.quoteText.setTextColor(quoteTextColor);
        binding.quoteRemoveButton.setImageTintList(ColorStateList.valueOf(textSecondaryColor));
        binding.quoteRemoveButton.setBackground(makeCircularRipple(rippleColor));

        binding.commentField.setTextColor(textPrimaryColor);
        binding.commentField.setHintTextColor(textTertiaryColor);
        binding.commentField.setBackground(makeStrokedRoundedRect(cardBackgroundColor, borderColor, 13f, 0.75f));
        binding.commentField.setOnFocusChangeListener((v, hasFocus) -> {
            if (binding == null) return;
            int strokeColor = hasFocus ? primaryActionColor : borderColor;
            float strokeWidthDp = hasFocus ? 1.5f : 0.75f;
            binding.commentField.setBackground(makeStrokedRoundedRect(cardBackgroundColor, strokeColor, 13f, strokeWidthDp));
        });

        binding.quoteButton.setBackgroundTintList(ColorStateList.valueOf(chipColor));
        binding.quoteButton.setTextColor(textPrimaryColor);
        binding.quoteButton.setIconTint(ColorStateList.valueOf(quoteAccentColor));
        binding.quoteButton.setRippleColor(ColorStateList.valueOf(rippleColor));

        binding.primaryButton.setBackgroundTintList(ColorStateList.valueOf(primaryActionColor));
        binding.primaryButton.setTextColor(ContextCompat.getColor(requireContext(), R.color.white));

        binding.secondaryButton.setTextColor(ReaderSheetPalette.destructiveArgb(theme));
        binding.secondaryButton.setRippleColor(ColorStateList.valueOf(rippleColor));
    }

    private void styleHeaderIconButton(ImageButton button, int iconRes, PrefConstants.ThemeValue theme) {
        float density = getResources().getDisplayMetrics().density;
        int circleInsetPx = Math.round(((42f - 30f) / 2f) * density);
        int iconPaddingPx = Math.round(((42f - 16f) / 2f) * density);

        GradientDrawable circle = new GradientDrawable();
        circle.setShape(GradientDrawable.OVAL);
        circle.setColor(ReaderSheetPalette.closeFillArgb(theme));

        GradientDrawable mask = new GradientDrawable();
        mask.setShape(GradientDrawable.OVAL);
        mask.setColor(Color.WHITE);

        button.setBackground(new RippleDrawable(
                ColorStateList.valueOf(ReaderSheetPalette.menuRowHighlightArgb(theme)),
                new InsetDrawable(circle, circleInsetPx),
                new InsetDrawable(mask, circleInsetPx)
        ));
        button.setImageResource(iconRes);
        button.setImageTintList(ColorStateList.valueOf(ReaderSheetPalette.textSecondaryArgb(theme)));
        button.setScaleType(ImageView.ScaleType.FIT_CENTER);
        button.setPadding(iconPaddingPx, iconPaddingPx, iconPaddingPx, iconPaddingPx);
    }

    private Drawable makeTopBorderedSheetDrawable(int fillColor, int borderColor, float topRadiusPx) {
        float[] radii = new float[]{topRadiusPx, topRadiusPx, topRadiusPx, topRadiusPx, 0f, 0f, 0f, 0f};
        GradientDrawable borderLayer = new GradientDrawable();
        borderLayer.setShape(GradientDrawable.RECTANGLE);
        borderLayer.setCornerRadii(radii);
        borderLayer.setColor(borderColor);

        GradientDrawable fillLayer = new GradientDrawable();
        fillLayer.setShape(GradientDrawable.RECTANGLE);
        fillLayer.setCornerRadii(radii);
        fillLayer.setColor(fillColor);

        int hairlinePx = Math.max(1, dp(1f));
        LayerDrawable layers = new LayerDrawable(new Drawable[]{borderLayer, fillLayer});
        layers.setLayerInset(1, 0, hairlinePx, 0, 0);
        return layers;
    }

    private Drawable makeCircularRipple(int rippleColor) {
        GradientDrawable mask = new GradientDrawable();
        mask.setShape(GradientDrawable.OVAL);
        mask.setColor(Color.WHITE);
        return new RippleDrawable(ColorStateList.valueOf(rippleColor), null, mask);
    }

    private void updatePrimaryButtonText() {
        if (binding == null) return;
        boolean hasComment = binding.commentField.getText() != null
                && !TextUtils.isEmpty(binding.commentField.getText().toString().trim());
        boolean hasQuote = !TextUtils.isEmpty(currentQuote);
        if (hasBeenShared) {
            binding.primaryButton.setText(R.string.share_update_button);
        } else {
            binding.primaryButton.setText((hasComment || hasQuote) ? R.string.share_with_comment : R.string.share_this_story);
        }
    }

    private GradientDrawable makeRoundedRect(int color, float radiusDp) {
        GradientDrawable drawable = new GradientDrawable();
        drawable.setShape(GradientDrawable.RECTANGLE);
        drawable.setCornerRadius(radiusDp * getResources().getDisplayMetrics().density);
        drawable.setColor(color);
        return drawable;
    }

    private GradientDrawable makeStrokedRoundedRect(int fillColor, int strokeColor, float cornerRadiusDp, float strokeWidthDp) {
        GradientDrawable drawable = makeRoundedRect(fillColor, cornerRadiusDp);
        int strokePx = Math.max(1, Math.round(strokeWidthDp * getResources().getDisplayMetrics().density));
        drawable.setStroke(strokePx, strokeColor);
        return drawable;
    }

    private int dp(float valueDp) {
        return Math.round(valueDp * getResources().getDisplayMetrics().density);
    }

    @Override
    public void onDestroyView() {
        binding = null;
        super.onDestroyView();
    }
}
