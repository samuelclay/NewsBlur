package com.newsblur.util;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;

import java.util.Locale;

/**
 * StoryListStyle.java defines the per-feed/folder story list layout (List, Magazine, Grid).
 * Legacy GRID_F / GRID_M / GRID_C constants are retained so existing SharedPreferences entries
 * deserialize safely and migrate into GRID + sg_cols inside PrefsRepo.kt.
 */
public enum StoryListStyle {

    LIST("list"),
    MAGAZINE("magazine"),
    GRID("grid"),
    GRID_F("grid_f"),
    GRID_M("grid_m"),
    GRID_C("grid_c");

    private final String parameterValue;

    StoryListStyle(String parameterValue) {
        this.parameterValue = parameterValue;
    }

    public String getParameterValue() {
        return parameterValue;
    }

    public boolean isGrid() {
        return this == GRID || this == GRID_F || this == GRID_M || this == GRID_C;
    }

    public boolean isMagazine() {
        return this == MAGAZINE;
    }

    @NonNull
    public StoryListStyle canonical() {
        return isGrid() ? GRID : this;
    }

    /** Returns the one-time sg_cols seed for legacy Android grid densities, or null otherwise. */
    @Nullable
    public String legacyGridColumns() {
        if (this == GRID_C) return "2";
        if (this == GRID_M) return "auto";
        if (this == GRID_F) return "3";
        return null;
    }

    @NonNull
    public static StoryListStyle safeValueOf(@Nullable String s) {
        if (s == null || s.isEmpty()) {
            return LIST;
        }
        try {
            return Enum.valueOf(StoryListStyle.class, s);
        } catch (IllegalArgumentException ignored) {
            String normalized = s.trim().toLowerCase(Locale.ROOT);
            for (StoryListStyle value : values()) {
                if (value.parameterValue.equals(normalized) || value.name().toLowerCase(Locale.ROOT).equals(normalized)) {
                    return value;
                }
            }
            return LIST;
        }
    }
}
