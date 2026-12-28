package com.newsblur.fragment;

import android.app.Dialog;
import android.content.res.ColorStateList;
import android.graphics.drawable.ColorDrawable;
import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ArrayAdapter;
import android.widget.CheckBox;
import android.widget.ListAdapter;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.core.widget.TextViewCompat;

import com.google.android.material.bottomsheet.BottomSheetDialogFragment;
import com.newsblur.R;
import com.newsblur.database.BlurDatabaseHelper;
import com.newsblur.databinding.DialogChoosefoldersBinding;
import com.newsblur.design.ReaderSheetPalette;
import com.newsblur.domain.Feed;
import com.newsblur.domain.Folder;
import com.newsblur.preference.PrefsRepo;
import com.newsblur.util.AppConstants;
import com.newsblur.util.FeedUtils;
import com.newsblur.util.NewsBlurBottomSheet;
import com.newsblur.util.PrefConstants;
import com.newsblur.util.UIUtils;

import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

import javax.inject.Inject;

import dagger.hilt.android.AndroidEntryPoint;

/**
 * ChooseFoldersFragment.java presents a feed's folder assignments in a half-height Window Light bottom sheet.
 */
@AndroidEntryPoint
public class ChooseFoldersFragment extends BottomSheetDialogFragment {

    private static final float SHEET_HEIGHT_FRACTION = 0.65f;

    @Inject
    BlurDatabaseHelper dbHelper;

    @Inject
    FeedUtils feedUtils;

    @Inject
    PrefsRepo prefsRepo;

    private Feed feed;
    private DialogChoosefoldersBinding binding;

    public static ChooseFoldersFragment newInstance(Feed feed) {
        ChooseFoldersFragment fragment = new ChooseFoldersFragment();
        Bundle args = new Bundle();
        args.putSerializable("feed", feed);
        fragment.setArguments(args);
        return fragment;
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
            NewsBlurBottomSheet.configureHalfHeight(dialog, SHEET_HEIGHT_FRACTION);
        }
    }

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater inflater, @Nullable ViewGroup container, @Nullable Bundle savedInstanceState) {
        feed = (Feed) requireArguments().getSerializable("feed");
        final List<Folder> folders = dbHelper.getFolders();
        Collections.sort(folders, Folder.FolderComparator);

        final Set<String> newFolders = new HashSet<>();
        final Set<String> oldFolders = new HashSet<>();
        for (Folder folder : folders) {
            if (folder.feedIds.contains(feed.feedId) && folder.name != null) {
                newFolders.add(folder.flatName());
                oldFolders.add(folder.flatName());
            }
        }

        PrefConstants.ThemeValue theme = prefsRepo.getResolvedTheme(requireContext());
        binding = DialogChoosefoldersBinding.inflate(inflater, container, false);
        binding.chooseFoldersList.setBackground(NewsBlurBottomSheet.makeCardDrawable(requireContext(), theme, 14f));
        binding.chooseFoldersList.setClipToOutline(true);
        binding.chooseFoldersList.setDivider(new ColorDrawable(ReaderSheetPalette.separatorArgb(theme)));
        binding.chooseFoldersList.setDividerHeight(Math.max(1, Math.round(0.75f * getResources().getDisplayMetrics().density)));

        final int textPrimary = ReaderSheetPalette.textPrimaryArgb(theme);
        final ColorStateList checkTint = new ColorStateList(
                new int[][]{
                        new int[]{android.R.attr.state_checked},
                        new int[]{},
                },
                new int[]{
                        ReaderSheetPalette.primaryActionArgb(theme),
                        ReaderSheetPalette.textTertiaryArgb(theme),
                }
        );

        ListAdapter adapter = new ArrayAdapter<>(requireContext(), R.layout.row_choosefolders, R.id.choosefolders_foldername, folders) {
            @NonNull
            @Override
            public View getView(final int position, @Nullable View convertView, @NonNull ViewGroup parent) {
                View v = super.getView(position, convertView, parent);
                CheckBox row = v.findViewById(R.id.choosefolders_foldername);
                Folder folder = folders.get(position);
                row.setText(AppConstants.ROOT_FOLDER.equals(folder.name) ? getString(R.string.discover_folder_top_level) : folder.name);
                row.setContentDescription(AppConstants.ROOT_FOLDER.equals(folder.name) ? row.getText() : folder.flatName());
                row.setTextColor(textPrimary);
                TextViewCompat.setCompoundDrawableTintList(row, checkTint);
                row.setPaddingRelative(UIUtils.dp2px(requireContext(), 14 + 24 * folder.depth()),
                        UIUtils.dp2px(requireContext(), 11), row.getPaddingEnd(), UIUtils.dp2px(requireContext(), 11));
                row.setChecked(newFolders.contains(folder.flatName()));
                row.setOnClickListener(view -> {
                    CheckBox box = (CheckBox) view;
                    if (box.isChecked()) {
                        newFolders.add(folder.flatName());
                    } else {
                        newFolders.remove(folder.flatName());
                    }
                });
                return v;
            }
        };
        binding.chooseFoldersList.setAdapter(adapter);

        String title = String.format(getResources().getString(R.string.title_choose_folders), feed.title);
        return NewsBlurBottomSheet.buildSheetContainer(
                requireContext(),
                title,
                theme,
                v -> dismiss(),
                binding.getRoot(),
                null,
                getString(R.string.dialog_folders_save),
                v -> {
                    feedUtils.moveFeedToFolders(requireContext(), feed.feedId, newFolders, oldFolders);
                    dismiss();
                },
                getString(R.string.alert_dialog_cancel),
                v -> dismiss(),
                true
        );
    }

    @Override
    public void onDestroyView() {
        binding = null;
        super.onDestroyView();
    }

}
