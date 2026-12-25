package com.newsblur.fragment;

import android.app.Dialog;
import android.content.res.ColorStateList;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.InsetDrawable;
import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import android.widget.RadioButton;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.core.widget.CompoundButtonCompat;

import com.google.android.material.bottomsheet.BottomSheetDialogFragment;
import com.newsblur.R;
import com.newsblur.databinding.InfrequentCutoffDialogBinding;
import com.newsblur.design.ReaderSheetPalette;
import com.newsblur.preference.PrefsRepo;
import com.newsblur.util.NewsBlurBottomSheet;
import com.newsblur.util.PrefConstants;
import com.newsblur.util.UIUtils;

import javax.inject.Inject;

import dagger.hilt.android.AndroidEntryPoint;

/**
 * InfrequentCutoffDialogFragment.java presents the infrequent stories/month threshold picker
 * inside a Window Light bottom sheet with a grouped 14dp card and NewsBlur green radio tints.
 */
@AndroidEntryPoint
public class InfrequentCutoffDialogFragment extends BottomSheetDialogFragment {

    @Inject
    PrefsRepo prefsRepo;

    private static final String CURRENT_CUTOFF = "currentCutoff";
    private int currentValue;
    private InfrequentCutoffDialogBinding binding;

    public static InfrequentCutoffDialogFragment newInstance(int currentValue) {
        InfrequentCutoffDialogFragment dialog = new InfrequentCutoffDialogFragment();
        Bundle args = new Bundle();
        args.putInt(CURRENT_CUTOFF, currentValue);
        dialog.setArguments(args);
        return dialog;
    }

    @NonNull
    @Override
    public Dialog onCreateDialog(@Nullable Bundle savedInstanceState) {
        return NewsBlurBottomSheet.createDialog(this);
    }

    @Override
    public void onStart() {
        super.onStart();
        Dialog dialog = getDialog();
        if (dialog != null) {
            NewsBlurBottomSheet.expandWithTheme(dialog, prefsRepo.getResolvedTheme(requireContext()));
        }
    }

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater inflater, @Nullable ViewGroup container, @Nullable Bundle savedInstanceState) {
        currentValue = requireArguments().getInt(CURRENT_CUTOFF);
        binding = InfrequentCutoffDialogBinding.inflate(inflater, container, false);
        PrefConstants.ThemeValue theme = prefsRepo.getResolvedTheme(requireContext());

        binding.cutoffRadioGroup.setBackground(NewsBlurBottomSheet.makeCardDrawable(requireContext(), theme, 14f));
        binding.cutoffRadioGroup.setClipToOutline(true);
        GradientDrawable divider = new GradientDrawable();
        divider.setSize(0, Math.max(1, Math.round(0.75f * getResources().getDisplayMetrics().density)));
        divider.setColor(ReaderSheetPalette.separatorArgb(theme));
        binding.cutoffRadioGroup.setDividerDrawable(new InsetDrawable(divider, UIUtils.dp2px(requireContext(), 48), 0, 0, 0));
        binding.cutoffRadioGroup.setShowDividers(LinearLayout.SHOW_DIVIDER_MIDDLE);

        ColorStateList radioTint = new ColorStateList(
                new int[][]{
                        new int[]{android.R.attr.state_checked},
                        new int[]{},
                },
                new int[]{
                        ReaderSheetPalette.primaryActionArgb(theme),
                        ReaderSheetPalette.textTertiaryArgb(theme),
                }
        );
        int textPrimary = ReaderSheetPalette.textPrimaryArgb(theme);
        int horizontalPad = UIUtils.dp2px(requireContext(), 12);
        RadioButton[] radios = {binding.radio5, binding.radio15, binding.radio30, binding.radio60, binding.radio90};
        int[] values = {5, 15, 30, 60, 90};
        for (int i = 0; i < radios.length; i++) {
            RadioButton radio = radios[i];
            int value = values[i];
            radio.setChecked(currentValue == value);
            radio.setTextColor(textPrimary);
            CompoundButtonCompat.setButtonTintList(radio, radioTint);
            ViewGroup.MarginLayoutParams params = (ViewGroup.MarginLayoutParams) radio.getLayoutParams();
            params.setMarginStart(horizontalPad);
            radio.setLayoutParams(params);
            radio.setOnClickListener(v -> selectCutoff(value));
        }

        return NewsBlurBottomSheet.buildSheetContainer(
                requireContext(),
                getString(R.string.infrequent_title),
                theme,
                v -> dismiss(),
                binding.getRoot(),
                getString(R.string.infrequent_choice_title)
        );
    }

    private void selectCutoff(int value) {
        if (currentValue != value && getActivity() instanceof InfrequentCutoffChangedListener) {
            ((InfrequentCutoffChangedListener) getActivity()).infrequentCutoffChanged(value);
        }
        dismiss();
    }

    @Override
    public void onDestroyView() {
        binding = null;
        super.onDestroyView();
    }

    public interface InfrequentCutoffChangedListener {
        void infrequentCutoffChanged(int newValue);
    }

}
