package com.newsblur.activity;

import android.os.Bundle;

import com.newsblur.R;
import com.newsblur.util.UIUtils;

public class SavedStoriesReading extends Reading {

    @Override
    protected void onCreate(Bundle savedInstanceBundle) {
        super.onCreate(savedInstanceBundle);

        String title = getResources().getString(R.string.saved_stories_title);
        int iconRes = R.drawable.ic_saved;
        if (fs.isAllHighlights()) {
            title = title + " - " + getResources().getString(R.string.highlights_title);
            iconRes = R.drawable.ic_highlights;
        } else if (fs.getSingleSavedTag() != null) {
            title = title + " - " + fs.getSingleSavedTag();
        }
        UIUtils.setupToolbar(this, iconRes, title, false);
    }

}
