package com.newsblur.database;

import static com.newsblur.util.AppConstants.ALL_SHARED_STORIES_GROUP_KEY;
import static com.newsblur.util.AppConstants.ALL_STORIES_GROUP_KEY;
import static com.newsblur.util.AppConstants.DAILY_BRIEFING_GROUP_KEY;
import static com.newsblur.util.AppConstants.GLOBAL_SHARED_STORIES_GROUP_KEY;
import static com.newsblur.util.AppConstants.GOOD_READS_GROUP_KEY;
import static com.newsblur.util.AppConstants.TIMELESS_READS_GROUP_KEY;
import static com.newsblur.util.AppConstants.INFREQUENT_SITE_STORIES_GROUP_KEY;
import static com.newsblur.util.AppConstants.LONG_READS_GROUP_KEY;
import static com.newsblur.util.AppConstants.READ_STORIES_GROUP_KEY;
import static com.newsblur.util.AppConstants.SAVED_SEARCHES_GROUP_KEY;
import static com.newsblur.util.AppConstants.SAVED_STORIES_GROUP_KEY;
import static com.newsblur.util.AppConstants.WIDELY_READ_STORIES_GROUP_KEY;

import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

import android.content.Context;
import android.graphics.Bitmap;
import android.util.Log;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.BaseExpandableListAdapter;
import android.widget.ExpandableListView;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.RelativeLayout;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.core.content.ContextCompat;

import com.google.android.material.progressindicator.CircularProgressIndicator;
import com.newsblur.R;
import com.newsblur.design.FeedListLayoutPalette;
import com.newsblur.domain.CustomIcon;
import com.newsblur.domain.Feed;
import com.newsblur.util.CustomIconRenderer;
import com.newsblur.domain.FeedQueryResult;
import com.newsblur.domain.Folder;
import com.newsblur.domain.FolderHierarchy;
import com.newsblur.domain.FolderQueryResult;
import com.newsblur.domain.SavedSearch;
import com.newsblur.domain.SavedStoryCountsQueryResult;
import com.newsblur.domain.StarredCount;
import com.newsblur.domain.SocialFeed;
import com.newsblur.preference.PrefsRepo;
import com.newsblur.util.Session;
import com.newsblur.util.AppConstants;
import com.newsblur.util.DailyBriefingFolderPlacementDecision;
import com.newsblur.util.FeedListOrder;
import com.newsblur.util.FeedListLayout;
import com.newsblur.util.FeedListLayoutStyle;
import com.newsblur.util.FeedListStyle;
import com.newsblur.util.PrefConstants;
import com.newsblur.util.ReaderAppearance;
import com.newsblur.util.SessionDataSource;
import com.newsblur.util.SpacingStyle;
import com.newsblur.util.FeedSet;
import com.newsblur.util.ImageLoader;
import com.newsblur.util.StateFilter;
import com.newsblur.util.TimelessReadsState;
import com.newsblur.util.UIUtils;
import com.newsblur.view.AnimatedFolderListView;

/**
 * Custom adapter to display a nested folder/feed list in an ExpandableListView.
 */
public class FolderListAdapter extends BaseExpandableListAdapter {

    private enum GroupType { GLOBAL_SHARED_STORIES, ALL_SHARED_STORIES, DAILY_BRIEFING, INFREQUENT_STORIES, WIDELY_READ_STORIES, LONG_READS, GOOD_READS, TIMELESS_READS, ALL_STORIES, FOLDER, READ_STORIES, SAVED_SEARCHES, SAVED_STORIES }
    private enum ChildType { SOCIAL_FEED, FEED, SAVED_BY_TAG, SAVED_SEARCH, TIMELESS_THEME }

    private final static float defaultTextSize_childName = 14;
    private final static float defaultTextSize_groupName = 13;
    private final static float defaultTextSize_count = 13;

    private final static float NONZERO_UNREADS_ALPHA = 0.87f;
    private final static float ZERO_UNREADS_ALPHA = 0.70f;
    private final static float INDICATOR_COLLAPSED_ROTATION = 0f;
    private final static float INDICATOR_EXPANDED_ROTATION = 180f;

    /** Social feed in display order. */
    private final List<SocialFeed> socialFeedsOrdered = new ArrayList<>();
    /** Active social feed in display order. */
    private final List<SocialFeed> socialFeedsActive = new ArrayList<>();
    /** Total neutral unreads for all social feeds. */
    public int totalSocialNeutCount = 0;
    /** Total positive unreads for all social feeds. */
    public int totalSocialPosiCount = 0;
    /** Total active feeds. */
    public int totalActiveFeedCount = 0;

    /** Feeds, indexed by feed ID. */
    private final Map<String,Feed> feeds = new LinkedHashMap<>();
    /** Neutral counts for active feeds, indexed by feed ID. */
    private final Map<String,Integer> feedNeutCounts = new LinkedHashMap<>();
    /** Positive counts for active feeds, indexed by feed ID. */
    private final Map<String,Integer> feedPosCounts = new LinkedHashMap<>();
    /** Total neutral unreads for all feeds. */
    public int totalNeutCount = 0;
    /** Total positive unreads for all feeds. */
    public int totalPosCount = 0;
    /** Saved counts for active feeds, indexed by feed ID. */
    private final Map<String,Integer> feedSavedCounts = new LinkedHashMap<>();

    /** Folders, indexed by canonical name. */
    private final Map<String,Folder> folders = new LinkedHashMap<>();
    /** Folders, indexed by flat name. */
    private final Map<String,Folder> flatFolders = new LinkedHashMap<>();
    /** Flat names of currently displayed folders in display order. */
    private List<String> activeFolderNames;
    /** List of currently displayed feeds for a folder, ordered the same as activeFolderNames. */
    private List<List<Feed>> activeFolderChildren;
    /** List of folder neutral counts, ordered the same as activeFolderNames. */
    private List<Integer> folderNeutCounts;
    /** List of foler positive counts, ordered the same as activeFolderNames. */
    private List<Integer> folderPosCounts;

    /** Starred story sets in display order. */
    private final List<StarredCount> starredCountsByTag = new ArrayList<>();
    /** Saved Searches */
    private final List<SavedSearch> savedSearches = new ArrayList<>();

    private int savedStoriesTotalCount;
    private boolean hasLoadedSavedStoriesCount;

    public int getSavedStoriesTotalCount() {
        return hasLoadedSavedStoriesCount ? Math.max(0, savedStoriesTotalCount) : -1;
    }

    /** A simple count of how many feeds/children are actually being displayed. */
    public int lastFeedCount = 0;

    /** Flat names of folders explicity closed by the user. */
    private final Set<String> closedFolders = new HashSet<String>();

    private final Context context;
	private final LayoutInflater inflater;
	private StateFilter currentState;
	private final ImageLoader iconLoader;
	private final BlurDatabaseHelper dbHelper;
    private final PrefsRepo prefsRepo;

    // since we want to implement a custom expando that does group collapse/expand, we need
    // a way to call back to those functions on the listview from the onclick listener of
    // views we crate for the list.
    public WeakReference<ExpandableListView> listBackref;

    private float textSize;
    private SpacingStyle spacingStyle;
    private final ReaderAppearance appearance;
    // FolderListAdapter.java: the Feed list layout of the Style screen, drawn on every row after its text is styled.
    private final FeedListLayoutStyle layoutStyle;

    // in order to implement the laggy disappearance of marked-read feeds, preserve the ID of
    // the last feed or folder viewed and force the DB to include it in the selection
    public String lastFeedViewedId;
    public String lastFolderViewed;
    @Nullable
    private Feed tryFeed;

    public String activeSearchQuery;

    @Nullable
    private Runnable toggleAllFoldersClickListener;

    /** The person's team (TeamState.kt), or null on no team, when the feed list draws nothing of a team. */
    @Nullable
    private com.newsblur.team.TeamState team;
    private final com.newsblur.team.TeamFeedListRows teamRows;

	public FolderListAdapter(Context context, StateFilter currentState, ImageLoader iconLoader, BlurDatabaseHelper dbHelper, PrefsRepo prefsRepo) {
        this.currentState = currentState;
        this.context = context;
		this.inflater = (LayoutInflater) context.getSystemService(Context.LAYOUT_INFLATER_SERVICE);
		this.iconLoader = iconLoader;
		this.dbHelper = dbHelper;
        this.prefsRepo = prefsRepo;

        textSize = prefsRepo.getListTextSize();
        spacingStyle = prefsRepo.getSpacingStyle();
        teamRows = new com.newsblur.team.TeamFeedListRows(context, iconLoader);
        appearance = new ReaderAppearance(context);
        layoutStyle = new FeedListLayoutStyle(context, appearance);
	}

    /** True for a folder of the reader's own, and false for the rows that only look like folders (All Stories, Saved Stories). */
    private boolean isRowFolder(int groupPosition) {
        if (!isValidGroupPosition(groupPosition)) return false;
        return !(isRowGlobalSharedStories(groupPosition) || isRowAllSharedStories(groupPosition) || isRowDailyBriefing(groupPosition)
                || isRowAllStories(groupPosition) || isRowInfrequentStories(groupPosition) || isRowWidelyReadStories(groupPosition)
                || isRowLongReads(groupPosition) || isRowGoodReads(groupPosition) || isRowReadStories(groupPosition)
                || isRowSavedSearches(groupPosition) || isRowSavedStories(groupPosition))
                && flatFolders.get(activeFolderNames.get(groupPosition)) != null;
    }

    // FolderListAdapter.java: under the Cards layout a top folder's card runs on through the folders inside it,
    // which this list shows as groups of their own right after it.
    private boolean cardContinuesAfter(int groupPosition) {
        return isRowFolder(groupPosition + 1) && getGroupFolder(groupPosition + 1).depth() > 0;
    }

    // FolderListAdapter.java: unread counts follow the Feeds style choice (FeedListStyle.kt) on every kind of row.
    private void styleCounts(View row) {
        FeedListLayoutPalette.Colors palette = layoutStyle.colors(prefsRepo.getResolvedTheme(context));
        FeedListStyle.styleCount(row.findViewById(R.id.row_feedneutral), FeedListStyle.Count.NEUTRAL, appearance, palette);
        FeedListStyle.styleCount(row.findViewById(R.id.row_feedpositive), FeedListStyle.Count.POSITIVE, appearance, palette);
        FeedListStyle.styleCount(row.findViewById(R.id.row_feedsaved), FeedListStyle.Count.SAVED, appearance, palette);
        FeedListStyle.styleCount(row.findViewById(R.id.row_foldersumneu), FeedListStyle.Count.NEUTRAL, appearance, palette);
        FeedListStyle.styleCount(row.findViewById(R.id.row_foldersumpos), FeedListStyle.Count.POSITIVE, appearance, palette);
        FeedListStyle.styleCount(row.findViewById(R.id.row_foldersum), FeedListStyle.Count.SAVED, appearance, palette);
    }

	@Override
	public synchronized View getGroupView(final int groupPosition, final boolean isExpanded, View convertView, ViewGroup parent) {
		View v = convertView;
        Folder boundFolder = null;
        if (isRowGlobalSharedStories(groupPosition)) {
            if (v == null) v = inflater.inflate(R.layout.row_global_shared_stories, null, false);
        } else if (isRowAllSharedStories(groupPosition)) {
            if (socialFeedsOrdered.isEmpty()) {
                return inflater.inflate(R.layout.row_hidden_folder, null, false);
            }
			v =  inflater.inflate(R.layout.row_all_shared_stories, null, false);
            if (currentState == StateFilter.BEST || (totalSocialNeutCount == 0)) {
                v.findViewById(R.id.row_foldersumneu).setVisibility(View.GONE);
            } else {
                v.findViewById(R.id.row_foldersumneu).setVisibility(View.VISIBLE);
                ((TextView) v.findViewById(R.id.row_foldersumneu)).setText(Integer.toString(totalSocialNeutCount));
            }
            if (totalSocialPosiCount == 0) {
                v.findViewById(R.id.row_foldersumpos).setVisibility(View.GONE);
            } else {
                v.findViewById(R.id.row_foldersumpos).setVisibility(View.VISIBLE);
                ((TextView) v.findViewById(R.id.row_foldersumpos)).setText(Integer.toString(totalSocialPosiCount));
            }
            v.findViewById(R.id.row_foldersums).setVisibility(isExpanded ? View.INVISIBLE : View.VISIBLE);
		} else if (isRowDailyBriefing(groupPosition)) {
			if (v == null) v =  inflater.inflate(R.layout.row_daily_briefing, null, false);
		} else if (isRowAllStories(groupPosition)) {
			if (v == null) v =  inflater.inflate(R.layout.row_all_stories, null, false);
		} else if (isRowInfrequentStories(groupPosition)) {
			if (v == null) v =  inflater.inflate(R.layout.row_infrequent_stories, null, false);
        } else if (isRowWidelyReadStories(groupPosition)) {
            if (v == null) v = inflater.inflate(R.layout.row_widely_read_stories, null, false);
        } else if (isRowLongReads(groupPosition)) {
            if (v == null) v = inflater.inflate(R.layout.row_long_reads, null, false);
        } else if (isRowGoodReads(groupPosition)) {
            if (v == null) v = inflater.inflate(R.layout.row_good_reads, null, false);
        } else if (isRowTimelessReads(groupPosition)) {
            if (v == null) v = inflater.inflate(R.layout.row_timeless_reads, null, false);
        } else if (isRowReadStories(groupPosition)) {
            if (v == null) v = inflater.inflate(R.layout.row_read_stories, null, false);
        } else if (isRowSavedSearches(groupPosition)) {
            if (savedSearches.isEmpty()) {
                return inflater.inflate(R.layout.row_hidden_folder, null, false);
            }
            v = inflater.inflate(R.layout.row_saved_searches, null, false);
        } else if (isRowSavedStories(groupPosition)) {
            if (v == null) v = inflater.inflate(R.layout.row_saved_stories, null, false);
            TextView savedSum = v.findViewById(R.id.row_foldersum);
            if (savedStoriesTotalCount > 0) {
                savedSum.setVisibility(View.VISIBLE);
                savedSum.setText(Integer.toString(savedStoriesTotalCount));
            } else {
                savedSum.setVisibility(View.GONE);
            }
		} else {
			if (v == null) v = inflater.inflate(R.layout.row_folder, parent, false);
            String folderName = activeFolderNames.get(groupPosition);
			TextView folderTitle = v.findViewById(R.id.row_foldername);
		    Folder folder = flatFolders.get(folderName);
            boundFolder = folder;
            folderTitle.setText(folder.name);
            folderTitle.setContentDescription(folderName);
            com.newsblur.team.TeamFolder teamFolder = com.newsblur.team.TeamFeedList.INSTANCE.teamFolder(team, folder);
            boolean teamRootRow = teamFolder != null && teamFolder.getRoot();
            v.setPaddingRelative(UIUtils.dp2px(context, 28 * folder.depth()), 0, 0, 0);
		    folderTitle.setTextSize(textSize * defaultTextSize_childName);
            bindCountViews(v, folderNeutCounts.get(groupPosition), folderPosCounts.get(groupPosition), false);
            v.findViewById(R.id.row_foldersums).setVisibility(isExpanded ? View.INVISIBLE : View.VISIBLE);
            ImageView folderIconView = v.findViewById(R.id.row_folder_icon);
            // FolderListAdapter.java: the team's top level folder keeps the team's glyph (TeamFeedListRows.kt).
            if ( folderIconView != null && !teamRootRow ) {
                CustomIcon customIcon = BlurDatabaseHelper.getFolderIcon(folderName);
                if (customIcon != null) {
                    int iconSize = UIUtils.dp2px(context, 19);
                    Bitmap iconBitmap = CustomIconRenderer.renderIcon(context, customIcon, iconSize);
                    if (iconBitmap != null) {
                        folderIconView.setImageBitmap(iconBitmap);
                    } else {
                        folderIconView.setImageResource(isExpanded ? R.drawable.ic_folder : R.drawable.ic_folder_closed);
                    }
                } else {
                    folderIconView.setImageResource(isExpanded ? R.drawable.ic_folder : R.drawable.ic_folder_closed);
                }
            }
		}

        @NonNull TextView groupNameView = v.findViewById(R.id.row_foldername);
        groupNameView.setTextSize(textSize * defaultTextSize_childName);
        int titleVerticalPadding = spacingStyle.getGroupTitleVerticalPadding(context);
        groupNameView.setPadding(0, titleVerticalPadding, 0, titleVerticalPadding);
        if (v.findViewById(R.id.row_folder_icon) != null && !isRowAllStories(groupPosition)) {
            FeedListStyle.styleFolderName(groupNameView, textSize * defaultTextSize_childName, appearance);
        }
        @Nullable TextView sumNeutView = v.findViewById(R.id.row_foldersumneu);
        if (sumNeutView != null ) sumNeutView.setTextSize(textSize * defaultTextSize_count);
        @Nullable TextView sumPosiView = v.findViewById(R.id.row_foldersumpos);
        if (sumPosiView != null ) sumPosiView.setTextSize(textSize * defaultTextSize_count);
        @Nullable TextView sumSavedView = v.findViewById(R.id.row_foldersum);
        if (sumSavedView != null ) sumSavedView.setTextSize(textSize * defaultTextSize_count);

        // if a group has a sub-view called row_folder_indicator, it will act as an expando
        @Nullable ImageView folderIndicatorView = v.findViewById(R.id.row_folder_indicator);
        if ( folderIndicatorView != null ) {
            folderIndicatorView.setImageResource(R.drawable.ic_arrow_up);
            if (isRowAllStories(groupPosition)) {
                bindIndicatorRotation(folderIndicatorView, !areAllVisibleFoldersCollapsed());
                folderIndicatorView.setOnClickListener(v1 -> toggleAllFolders(folderIndicatorView));
            } else {
                bindIndicatorRotation(folderIndicatorView, isExpanded);
			    folderIndicatorView.setOnClickListener(v1 -> toggleGroup(folderIndicatorView, groupPosition));
            }
        }

        styleCounts(v);
        PrefConstants.ThemeValue theme = prefsRepo.getResolvedTheme(context);
        TextView staffBadgeView = v.findViewById(R.id.row_staff_badge);
        if (staffBadgeView != null) {
            int badgeColorRes;
            if (theme == PrefConstants.ThemeValue.SEPIA) {
                badgeColorRes = R.color.staff_badge_sepia;
            } else if (theme == PrefConstants.ThemeValue.DARK) {
                badgeColorRes = R.color.staff_badge_dark;
            } else if (theme == PrefConstants.ThemeValue.BLACK) {
                badgeColorRes = R.color.staff_badge_black;
            } else {
                badgeColorRes = R.color.staff_badge_light;
            }
            staffBadgeView.setTextColor(ContextCompat.getColor(context, badgeColorRes));
        }
        if (boundFolder != null) {
            // FolderListAdapter.java: unwrap any prior team band before layoutStyle caches/restores the row's
            // own background, then let TeamFeedListRows.kt decorate the team folder and overlay its band.
            teamRows.clearBand(v);
            // A nested folder whose parent is not shown starts a card of its own.
            boolean startsCard = boundFolder.depth() == 0 || !isRowFolder(groupPosition - 1);
            boolean hasRowsAfter = (isExpanded && getChildrenCount(groupPosition) > 0) || cardContinuesAfter(groupPosition);
            layoutStyle.styleFolderRow(v, boundFolder.name, boundFolder.depth(), isExpanded,
                    FeedListLayout.cardPart(startsCard, hasRowsAfter), theme);
            teamRows.bindFolder(v, boundFolder, team, isDarkTheme());
        } else {
            layoutStyle.styleOtherRow(v, R.id.row_foldername, theme);
        }
		return v;
	}

    /**
     * handle clicks on group view expandos. we need to launch custom actions when the user clicks
     * on groups anywhere other than an expando, so the default onGroupClick action in the Listview
     * is overridden in the fragment that uses this adapter.
     */
    private void toggleGroup(@NonNull ImageView indicatorView, int groupPosition) {
        ExpandableListView list = listBackref.get();
        if (list == null) return;

        boolean isExpanded = list.isGroupExpanded(groupPosition);
        Runnable change = () -> {
            if (isExpanded) {
                list.collapseGroup(groupPosition);
            } else {
                // AnimatedFolderListView.kt owns movement; ExpandableListView's optional animation is a separate scroll.
                list.expandGroup(groupPosition, false);
            }
        };
        if (list instanceof AnimatedFolderListView) {
            ((AnimatedFolderListView) list).animateGroupChange(groupPosition, !isExpanded, change);
        } else {
            change.run();
        }
    }

    private void toggleAllFolders(@NonNull ImageView indicatorView) {
        if (toggleAllFoldersClickListener != null) {
            ExpandableListView list = listBackref.get();
            if (list instanceof AnimatedFolderListView) {
                ((AnimatedFolderListView) list).animateGroupChange(getRootFolderIndex(),
                        areAllVisibleFoldersCollapsed(), toggleAllFoldersClickListener);
            } else {
                toggleAllFoldersClickListener.run();
            }
        }
    }

    private void bindIndicatorRotation(@NonNull ImageView indicatorView, boolean expanded) {
        indicatorView.animate().cancel();
        indicatorView.setRotation(expanded ? INDICATOR_EXPANDED_ROTATION : INDICATOR_COLLAPSED_ROTATION);
    }

	@Override
	public synchronized View getChildView(int groupPosition, int childPosition, boolean isLastChild, View convertView, ViewGroup parent) {
		View v = convertView;
        Feed boundFeed = null;
        int otherNameId = R.id.row_socialfeed_name;
		int titleVerticalPadding = spacingStyle.getChildTitleVerticalPadding(context);
		if (isRowAllSharedStories(groupPosition)) {
            if (v == null) v = inflater.inflate(R.layout.row_socialfeed, parent, false);
            SocialFeed f = socialFeedsActive.get(childPosition);
            TextView nameView = v.findViewById(R.id.row_socialfeed_name);
            nameView.setText(f.feedTitle);
            nameView.setTextSize(textSize * defaultTextSize_childName);
            nameView.setPaddingRelative(nameView.getPaddingStart(), titleVerticalPadding, nameView.getPaddingEnd(), titleVerticalPadding);
            ImageView iconView = v.findViewById(R.id.row_socialfeed_icon);
            iconLoader.displayImage(f.photoUrl, iconView);
            TextView neutCounter = v.findViewById(R.id.row_socialsumneu);
            if (f.neutralCount > 0 && currentState != StateFilter.BEST) {
                neutCounter.setVisibility(View.VISIBLE);
                neutCounter.setText(Integer.toString(checkNegativeUnreads(f.neutralCount)));
            } else {
                neutCounter.setVisibility(View.GONE);
            }
            TextView posCounter = v.findViewById(R.id.row_socialsumpos);
            if (f.positiveCount > 0) {
                posCounter.setVisibility(View.VISIBLE);
                posCounter.setText(Integer.toString(checkNegativeUnreads(f.positiveCount)));
            } else {
                posCounter.setVisibility(View.GONE);
            }
            neutCounter.setTextSize(textSize * defaultTextSize_count);
            posCounter.setTextSize(textSize * defaultTextSize_count);
            if ((f.neutralCount <= 0) && (f.positiveCount <= 0)) {
                nameView.setAlpha(ZERO_UNREADS_ALPHA);
                iconView.setAlpha(ZERO_UNREADS_ALPHA);
            } else {
                nameView.setAlpha(NONZERO_UNREADS_ALPHA);
                iconView.setAlpha(NONZERO_UNREADS_ALPHA);
            }
        } else if (isRowSavedStories(groupPosition)) {
            if (v == null) v = inflater.inflate(R.layout.row_saved_tag, parent, false);
            otherNameId = R.id.row_tag_name;
            StarredCount sc = starredCountsByTag.get(childPosition);
            ImageView iconView = v.findViewById(R.id.row_tag_icon);
            TextView nameView = v.findViewById(R.id.row_tag_name);
            if (sc.isHighlights) {
                iconView.setImageResource(R.drawable.ic_highlights);
                nameView.setText(R.string.highlights_title);
            } else {
                iconView.setImageResource(R.drawable.ic_tag);
                nameView.setText(sc.tag);
            }
            nameView.setTextSize(textSize * defaultTextSize_childName);
            nameView.setAlpha(NONZERO_UNREADS_ALPHA);
            nameView.setPaddingRelative(nameView.getPaddingStart(), titleVerticalPadding, nameView.getPaddingEnd(), titleVerticalPadding);
            TextView savedCounter = v.findViewById(R.id.row_saved_tag_sum);
            savedCounter.setText(Integer.toString(checkNegativeUnreads(sc.count)));
            savedCounter.setTextSize(textSize * defaultTextSize_count);
        } else if (isRowTimelessReads(groupPosition)) {
            if (v == null) v = inflater.inflate(R.layout.row_timeless_theme, parent, false);
            otherNameId = R.id.row_timeless_theme_name;
            TimelessReadsState.ThemeItem item = TimelessReadsState.SIDEBAR_ITEMS.get(childPosition);
            PrefConstants.ThemeValue resolvedTheme = prefsRepo.getResolvedTheme(context);
            View divider = v.findViewById(R.id.row_timeless_divider);
            if (divider != null) {
                divider.setVisibility(TimelessReadsState.isFirstFormatItem(childPosition) ? View.VISIBLE : View.GONE);
            }
            ImageView dot = v.findViewById(R.id.row_timeless_dot);
            if (dot != null) {
                dot.setImageDrawable(
                    TimelessReadsState.buildThemePillDrawable(context, item.getSlug(), resolvedTheme)
                );
            }
            TextView nameView = v.findViewById(R.id.row_timeless_theme_name);
            nameView.setText(item.getNameRes());
            nameView.setTextSize(textSize * defaultTextSize_childName);
            nameView.setAlpha(NONZERO_UNREADS_ALPHA);
            nameView.setPaddingRelative(nameView.getPaddingStart(), titleVerticalPadding, nameView.getPaddingEnd(), titleVerticalPadding);
            TextView countView = v.findViewById(R.id.row_timeless_theme_count);
            if (countView != null) {
                String countText = "hidden".equals(appearance.value("fl_counts"))
                        ? null
                        : TimelessReadsState.formattedThemeCount(item.getSlug(), java.util.Locale.getDefault());
                if (countText != null) {
                    countView.setVisibility(View.VISIBLE);
                    countView.setText(countText);
                    countView.setTextSize(textSize * defaultTextSize_count);
                    countView.setTextColor(ContextCompat.getColor(context, TimelessReadsState.themeCountColorRes(resolvedTheme)));
                } else {
                    countView.setVisibility(View.GONE);
                }
            }
		} else if (isRowSavedSearches(groupPosition)) {
            if (v == null) v = inflater.inflate(R.layout.row_saved_search_child, parent, false);
            otherNameId = R.id.row_saved_search_title;
            SavedSearch ss = savedSearches.get(childPosition);
            TextView nameView = v.findViewById(R.id.row_saved_search_title);
            nameView.setText(UIUtils.fromHtml(ss.feedTitle));
            nameView.setPaddingRelative(nameView.getPaddingStart(), titleVerticalPadding, nameView.getPaddingEnd(), titleVerticalPadding);
            ImageView iconView = v.findViewById(R.id.row_saved_search_icon);
            iconLoader.preCheck(ss.faviconUrl, iconView);
            iconLoader.displayImage(ss.faviconUrl, iconView);
        } else {
            if (v == null) v = inflater.inflate(R.layout.row_feed, parent, false);
            Feed f = activeFolderChildren.get(groupPosition).get(childPosition);
            boundFeed = f;
            FrameLayout containerTitle = v.findViewById(R.id.row_title);
            int rowMarginStart = isRowAllStories(groupPosition) ? 0 : UIUtils.dp2px(context, 28 * (getGroupFolder(groupPosition).depth() + 1));
            RelativeLayout.LayoutParams lp = (RelativeLayout.LayoutParams) containerTitle.getLayoutParams();
            lp.setMarginStart(rowMarginStart);
            containerTitle.setLayoutParams(lp);
            TextView nameView = v.findViewById(R.id.row_feedname);
            nameView.setText(f.title);
            nameView.setTextSize(textSize * defaultTextSize_childName);
            nameView.setPaddingRelative(nameView.getPaddingStart(), titleVerticalPadding, nameView.getPaddingEnd(), titleVerticalPadding);
            ImageView iconView = v.findViewById(R.id.row_feedfavicon);
            // FolderListAdapter.java skips favicon loads when icons are off or replaced by Color dots so an
            // async ImageLoader callback cannot flip a recycled row's icon back to VISIBLE over its dot.
            boolean hideFavicon = !appearance.isOn("fl_favicons") || layoutStyle.current() == FeedListLayout.COLORDOTS;
            if (hideFavicon) {
                iconLoader.cancel(iconView);
                iconView.setImageDrawable(null);
            } else {
                CustomIcon customFeedIcon = BlurDatabaseHelper.getFeedIcon(f.feedId);
                if (customFeedIcon != null) {
                    int iconSize = UIUtils.dp2px(context, 19);
                    Bitmap iconBitmap = CustomIconRenderer.renderIcon(context, customFeedIcon, iconSize);
                    if (iconBitmap != null) {
                        iconLoader.cancel(iconView);
                        iconView.setImageBitmap(iconBitmap);
                    } else {
                        iconLoader.preCheck(f.faviconUrl, iconView);
                        iconLoader.displayImage(f.faviconUrl, iconView);
                    }
                } else {
                    iconLoader.preCheck(f.faviconUrl, iconView);
                    iconLoader.displayImage(f.faviconUrl, iconView);
                }
            }
            TextView neutCounter = v.findViewById(R.id.row_feedneutral);
            TextView posCounter = v.findViewById(R.id.row_feedpositive);
            TextView savedCounter = v.findViewById(R.id.row_feedsaved);
            ImageView muteIcon = v.findViewById(R.id.row_feedmuteicon);
            CircularProgressIndicator fetchingIcon = v.findViewById(R.id.row_feedfetching);
            if (!f.active) {
                muteIcon.setVisibility(View.VISIBLE);
                neutCounter.setVisibility(View.GONE);
                posCounter.setVisibility(View.GONE);
                savedCounter.setVisibility(View.GONE);
                fetchingIcon.setVisibility(View.GONE);
                fetchingIcon.setProgress(100);
                nameView.setAlpha(ZERO_UNREADS_ALPHA);
                iconView.setAlpha(ZERO_UNREADS_ALPHA);
            } else if (f.fetchPending) {
                muteIcon.setVisibility(View.GONE);
                neutCounter.setVisibility(View.GONE);
                posCounter.setVisibility(View.GONE);
                savedCounter.setVisibility(View.GONE);
                fetchingIcon.setVisibility(View.VISIBLE);
                fetchingIcon.setProgress(0);
                nameView.setAlpha(NONZERO_UNREADS_ALPHA);
                iconView.setAlpha(NONZERO_UNREADS_ALPHA);
            } else if (currentState == StateFilter.SAVED) {
                muteIcon.setVisibility(View.GONE);
                neutCounter.setVisibility(View.GONE);
                posCounter.setVisibility(View.GONE);
                savedCounter.setVisibility(View.VISIBLE);
                savedCounter.setText(Integer.toString(zeroForNull(feedSavedCounts.get(f.feedId))));
                fetchingIcon.setVisibility(View.GONE);
                fetchingIcon.setProgress(100);
                nameView.setAlpha(NONZERO_UNREADS_ALPHA);
                iconView.setAlpha(NONZERO_UNREADS_ALPHA);
            } else if (currentState == StateFilter.BEST) {
                muteIcon.setVisibility(View.GONE);
                neutCounter.setVisibility(View.GONE);
                savedCounter.setVisibility(View.GONE);
                posCounter.setVisibility(View.VISIBLE);
                fetchingIcon.setVisibility(View.GONE);
                fetchingIcon.setProgress(100);
                if (f.positiveCount <= 0) {
                    posCounter.setVisibility(View.GONE);
                    nameView.setAlpha(ZERO_UNREADS_ALPHA);
                    iconView.setAlpha(ZERO_UNREADS_ALPHA);
                } else {
                    posCounter.setText(Integer.toString(checkNegativeUnreads(f.positiveCount)));
                    nameView.setAlpha(NONZERO_UNREADS_ALPHA);
                    iconView.setAlpha(NONZERO_UNREADS_ALPHA);
                }
            } else {
                muteIcon.setVisibility(View.GONE);
                savedCounter.setVisibility(View.GONE);
                if (f.neutralCount > 0) {
                    neutCounter.setVisibility(View.VISIBLE);
                    neutCounter.setText(Integer.toString(checkNegativeUnreads(f.neutralCount)));
                } else {
                    neutCounter.setVisibility(View.GONE);
                }
                if (f.positiveCount > 0) {
                    posCounter.setVisibility(View.VISIBLE);
                    posCounter.setText(Integer.toString(checkNegativeUnreads(f.positiveCount)));
                } else {
                    posCounter.setVisibility(View.GONE);
                }
                fetchingIcon.setVisibility(View.GONE);
                fetchingIcon.setProgress(100);
                if ((f.neutralCount <= 0) && (f.positiveCount <= 0)) {
                    nameView.setAlpha(ZERO_UNREADS_ALPHA);
                    iconView.setAlpha(ZERO_UNREADS_ALPHA);
                } else {
                    nameView.setAlpha(NONZERO_UNREADS_ALPHA);
                    iconView.setAlpha(NONZERO_UNREADS_ALPHA);
                }
            }
            neutCounter.setTextSize(textSize * defaultTextSize_count);
            posCounter.setTextSize(textSize * defaultTextSize_count);
            savedCounter.setTextSize(textSize * defaultTextSize_count);
            FeedListStyle.styleFeedRow(nameView, iconView, appearance);
		}
        styleCounts(v);
        PrefConstants.ThemeValue theme = prefsRepo.getResolvedTheme(context);
        if (boundFeed != null) {
            // FolderListAdapter.java: unwrap any prior team band before layoutStyle caches/restores the row's
            // own background, then overlay the team site's band, muted line and badge (TeamFeedListRows.kt).
            teamRows.clearBand(v);
            // FolderListAdapter.java: what the feed list's layout needs to know of the site: where it sits, and
            // whether it has stories to read under the list's filter (FeedListLayoutStyle.kt).
            int folderDepth = isRowAllStories(groupPosition) ? -1 : getGroupFolder(groupPosition).depth();
            boolean isCounted = boundFeed.active && !boundFeed.fetchPending && currentState != StateFilter.SAVED;
            int unreadCount = currentState == StateFilter.BEST
                    ? Math.max(boundFeed.positiveCount, 0)
                    : Math.max(boundFeed.neutralCount, 0) + Math.max(boundFeed.positiveCount, 0);
            boolean hasUnread = currentState == StateFilter.SAVED
                    ? boundFeed.active && zeroForNull(feedSavedCounts.get(boundFeed.feedId)) > 0
                    : isCounted && unreadCount > 0;
            boolean hasRowsAfter = !isLastChild || cardContinuesAfter(groupPosition);
            layoutStyle.styleFeedRow(v, boundFeed, folderDepth, hasUnread, unreadCount, isCounted,
                    FeedListLayout.cardPart(false, hasRowsAfter), titleVerticalPadding, theme);
            teamRows.bindFeed(v, boundFeed, isRowAllStories(groupPosition) ? null : getGroupFolder(groupPosition), team);
        } else {
            layoutStyle.styleOtherRow(v, otherNameId, theme);
        }
		return v;
	}

    @Override
	public synchronized FeedSet getGroup(int groupPosition) {
        if (isRowGlobalSharedStories(groupPosition)) {
            return FeedSet.globalShared();
        } else if (isRowAllSharedStories(groupPosition)) {
            return FeedSet.allSocialFeeds();
        } else if (isRowDailyBriefing(groupPosition)) {
            return FeedSet.dailyBriefing();
        } else if (isRowAllStories(groupPosition)) {
            if (currentState == StateFilter.SAVED) return FeedSet.allSaved();
            return FeedSet.allFeeds();
        } else if (isRowInfrequentStories(groupPosition)) {
            return FeedSet.infrequentFeeds();
        } else if (isRowWidelyReadStories(groupPosition)) {
            return FeedSet.widelyReadStories();
        } else if (isRowLongReads(groupPosition)) {
            return FeedSet.longReads();
        } else if (isRowGoodReads(groupPosition)) {
            return FeedSet.goodReads();
        } else if (isRowTimelessReads(groupPosition)) {
            return FeedSet.timelessReads();
        } else if (isRowReadStories(groupPosition)) {
            return FeedSet.allRead();
        } else if (isRowSavedStories(groupPosition)) {
            return FeedSet.allSaved();
        } else {
            String folderName = getGroupFolderName(groupPosition);
            FeedSet fs = dbHelper.feedSetFromFolderName(folderName);
            if (currentState == StateFilter.SAVED) fs.setFilterSaved(true);
            return fs;
        }
	}

    /**
     * Get the canonical (not flattened with parents) name of the folder at the given group position.
     * Supports normal folders only, not special all-type meta-folders.
     */
    public String getGroupFolderName(int groupPosition) {
        if (isRowRootFolder(groupPosition)) return AppConstants.ROOT_FOLDER;
        String flatFolderName = activeFolderNames.get(groupPosition);
        Folder folder = flatFolders.get(flatFolderName);
        return folder.flatName();
    }

    public Folder getGroupFolder(int groupPosition) {
        if (!isValidGroupPosition(groupPosition)) return null;
        String flatFolderName = activeFolderNames.get(groupPosition);
        return flatFolders.get(flatFolderName);
    }

	@Override
	public synchronized int getGroupCount() {
        if (activeFolderNames == null) return 0;
		return (activeFolderNames.size());
	}

	@Override
	public synchronized long getGroupId(int groupPosition) {
        return activeFolderNames.get(groupPosition).hashCode();
	}

	@Override
	public synchronized int getChildrenCount(int groupPosition) {
		if (isRowAllSharedStories(groupPosition)) {
			return socialFeedsActive.size();
        } else if (isRowSavedStories(groupPosition)) {
            return starredCountsByTag.size();
        } else if (isRowTimelessReads(groupPosition)) {
            return TimelessReadsState.SIDEBAR_ITEMS.size();
		} else if (isRowSavedSearches(groupPosition)) {
		    return savedSearches.size();
        } else {
            return activeFolderChildren.get(groupPosition).size();
		}
	}

	@Override
	public synchronized FeedSet getChild(int groupPosition, int childPosition) {
		if (isRowAllSharedStories(groupPosition)) {
            SocialFeed socialFeed = socialFeedsActive.get(childPosition);
            return FeedSet.singleSocialFeed(socialFeed.userId, socialFeed.username);
        } else if (isRowSavedStories(groupPosition)) {
            StarredCount sc = starredCountsByTag.get(childPosition);
            return sc.isHighlights ? FeedSet.allHighlights() : FeedSet.singleSavedTag(sc.tag);
        } else if (isRowTimelessReads(groupPosition)) {
            TimelessReadsState.ThemeItem item = TimelessReadsState.SIDEBAR_ITEMS.get(childPosition);
            return FeedSet.timelessTheme(item.getSlug());
        } else if (isRowSavedSearches(groupPosition)) {
		    SavedSearch savedSearch = savedSearches.get(childPosition);
		    return FeedSet.singleSavedSearch(savedSearch.feedId, savedSearch.query);
        } else {
            Feed feed = activeFolderChildren.get(groupPosition).get(childPosition);
            FeedSet fs = FeedSet.singleFeed(feed.feedId);
            if (!feed.active) fs.setMuted(true);
            if (currentState == StateFilter.SAVED) fs.setFilterSaved(true);
            return fs;
		}
	}

	@Override
    public synchronized long getChildId(int groupPosition, int childPosition) {
		return getChild(groupPosition, childPosition).hashCode();
	}

    public synchronized String getGroupUniqueName(int groupPosition) {
        // these "names" aren't actually what is used to render the row, but are used
        // by the fragment for tracking row identity to save open/close preferences
        return activeFolderNames.get(groupPosition);
	}

    public void setToggleAllFoldersClickListener(@Nullable Runnable toggleAllFoldersClickListener) {
        this.toggleAllFoldersClickListener = toggleAllFoldersClickListener;
    }

    public boolean isRowGlobalSharedStories(int groupPosition) {
        return GLOBAL_SHARED_STORIES_GROUP_KEY.equals(activeFolderNames.get(groupPosition));
    }

    public boolean isRowAllSharedStories(int groupPosition) {
        return ALL_SHARED_STORIES_GROUP_KEY.equals(activeFolderNames.get(groupPosition));
    }

    public boolean isRowAllStories(int groupPosition) {
        return ALL_STORIES_GROUP_KEY.equals(activeFolderNames.get(groupPosition));
    }

    public boolean isRowDailyBriefing(int groupPosition) {
        return DAILY_BRIEFING_GROUP_KEY.equals(activeFolderNames.get(groupPosition));
    }

    public boolean isRowInfrequentStories(int groupPosition) {
        return INFREQUENT_SITE_STORIES_GROUP_KEY.equals(activeFolderNames.get(groupPosition));
    }

    public boolean isRowWidelyReadStories(int groupPosition) {
        return WIDELY_READ_STORIES_GROUP_KEY.equals(activeFolderNames.get(groupPosition));
    }

    public boolean isRowLongReads(int groupPosition) {
        return LONG_READS_GROUP_KEY.equals(activeFolderNames.get(groupPosition));
    }

    public boolean isRowGoodReads(int groupPosition) {
        return GOOD_READS_GROUP_KEY.equals(activeFolderNames.get(groupPosition));
    }

    public boolean isRowTimelessReads(int groupPosition) {
        return TIMELESS_READS_GROUP_KEY.equals(activeFolderNames.get(groupPosition));
    }

    public boolean isRowReadStories(int groupPosition) {
        return READ_STORIES_GROUP_KEY.equals(activeFolderNames.get(groupPosition));
    }

    public boolean isRowSavedStories(int groupPosition) {
        return SAVED_STORIES_GROUP_KEY.equals(activeFolderNames.get(groupPosition));
    }

    public boolean isRowSavedSearches(int groupPosition) {
        return SAVED_SEARCHES_GROUP_KEY.equals(activeFolderNames.get(groupPosition));
    }

    public boolean isNormalFolder(int groupPosition) {
        return !isRowGlobalSharedStories(groupPosition) &&
               !isRowAllSharedStories(groupPosition) &&
               !isRowDailyBriefing(groupPosition) &&
               !isRowAllStories(groupPosition) &&
               !isRowInfrequentStories(groupPosition) &&
               !isRowWidelyReadStories(groupPosition) &&
               !isRowLongReads(groupPosition) &&
               !isRowGoodReads(groupPosition) &&
               !isRowTimelessReads(groupPosition) &&
               !isRowReadStories(groupPosition) &&
               !isRowSavedStories(groupPosition) &&
               !isRowSavedSearches(groupPosition);
    }

    /**
     * Determines if the row at the specified position is last of the special rows, under which
     * un-foldered "root level" feeds are created as children.  These feeds are not in any folder,
     * but the UI convention is that they appear below special rows and above folders.
     */
    public boolean isRowRootFolder(int groupPosition) {
        return isRowAllStories(groupPosition);
    }

    private int getRootFolderIndex() {
        return activeFolderNames.indexOf(ALL_STORIES_GROUP_KEY);
    }

	public synchronized void setSocialFeeds(@NonNull List<SocialFeed> socialFeeds) {
        socialFeedsOrdered.clear();
        socialFeedsOrdered.addAll(socialFeeds);
        recountSocialFeeds();
    }

    private void recountSocialFeeds() {
        socialFeedsActive.clear();
        totalSocialNeutCount = 0;
        totalSocialPosiCount = 0;
        for (SocialFeed f : socialFeedsOrdered) {
            totalSocialNeutCount += checkNegativeUnreads(f.neutralCount);
            totalSocialPosiCount += checkNegativeUnreads(f.positiveCount);
            if ( (currentState == StateFilter.ALL) ||
                 ((currentState == StateFilter.SOME) && (f.neutralCount > 0 || f.positiveCount > 0)) ||
                 ((currentState == StateFilter.BEST) && (f.positiveCount > 0)) ) {
                if ((activeSearchQuery == null) || (f.feedTitle.toLowerCase().indexOf(activeSearchQuery.toLowerCase()) >= 0)) {
                    socialFeedsActive.add(f);
                }
            }
        }

        recountChildren();
        notifyDataSetChanged();
	}

    public synchronized void setFolders(FolderQueryResult foldersResult) {
        folders.clear();
        flatFolders.clear();
        folders.putAll(foldersResult.getFolders());
        flatFolders.putAll(foldersResult.getFlatFolders());
        team = foldersResult.getTeam();
        com.newsblur.network.FolderPath.setFolders(flatFolders.values());
        closedFolders.clear();
        for (String path : flatFolders.keySet()) {
            if (!prefsRepo.getBoolean(AppConstants.FOLDER_PRE + "_" + path, true)) closedFolders.add(path);
        }

        recountFeeds();
        notifyDataSetChanged();
    }

	public synchronized void setFeeds(FeedQueryResult feedQueryResult) {
        feeds.clear();
        feeds.putAll(feedQueryResult.getFeeds());
        feedNeutCounts.clear();
        feedNeutCounts.putAll(feedQueryResult.getFeedNeutCounts());
        feedPosCounts.clear();
        feedPosCounts.putAll(feedQueryResult.getFeedPosCounts());
        totalNeutCount = feedQueryResult.getTotalNeutCount();
        totalPosCount = feedQueryResult.getTotalPosCount();
        totalActiveFeedCount = feedQueryResult.getTotalActiveFeedCount();

        recountFeeds();
        notifyDataSetChanged();
	}

	public synchronized void setStarredCount(SavedStoryCountsQueryResult result) {
        starredCountsByTag.clear();
        feedSavedCounts.clear();
        starredCountsByTag.addAll(result.getStarredCountsByTag());
        feedSavedCounts.putAll(result.getFeedSavedCounts());
        if (result.getSavedStoriesTotalCount() != null) {
            savedStoriesTotalCount = result.getSavedStoriesTotalCount();
            hasLoadedSavedStoriesCount = true;
        }

        recountFeeds();
        notifyDataSetChanged();
	}

    public synchronized void setSavedSearches(List<SavedSearch> savedSearches) {
        this.savedSearches.clear();
        this.savedSearches.addAll(savedSearches);
        notifyDataSetChanged();
    }

    public synchronized List<String> getAllFolderFlatNames() {
        List<String> folderFlatNames = new ArrayList<>(flatFolders.keySet());
        folderFlatNames.remove(AppConstants.ROOT_FOLDER);
        return folderFlatNames;
    }

    public synchronized void setAllFoldersClosed(boolean closed) {
        closedFolders.clear();
        if (closed) {
            for (String folderName : folders.keySet()) {
                if (!AppConstants.ROOT_FOLDER.equals(folderName)) {
                    closedFolders.add(folderName);
                }
            }
        }
        forceRecount();
    }

    public synchronized boolean areAllVisibleFoldersCollapsed() {
        if (activeFolderNames == null) return false;

        boolean hasVisibleFolders = false;
        for (int groupPosition = 0; groupPosition < activeFolderNames.size(); groupPosition++) {
            if (!isNormalFolder(groupPosition)) continue;

            hasVisibleFolders = true;
            Folder folder = flatFolders.get(activeFolderNames.get(groupPosition));
            if ((folder != null) && !closedFolders.contains(folder.flatName())) {
                return false;
            }
        }

        return hasVisibleFolders;
    }

    private void recountFeeds() {
        if ((folders == null) || (feeds == null)) return;
        // re-init our local vars
        activeFolderNames = new ArrayList<String>();
        activeFolderChildren = new ArrayList<List<Feed>>();
        folderNeutCounts = new ArrayList<Integer>();
        folderPosCounts = new ArrayList<Integer>();

        List<String> topLevelRows = new ArrayList<String>();
        if (prefsRepo.isEnableRowInfrequent() && (currentState != StateFilter.SAVED)) topLevelRows.add(INFREQUENT_SITE_STORIES_GROUP_KEY);
        topLevelRows.add(ALL_STORIES_GROUP_KEY);
        if (currentState != StateFilter.SAVED) {
            topLevelRows = new ArrayList<String>(DailyBriefingFolderPlacementDecision.orderedFolderNames(topLevelRows, prefsRepo.isEnableRowDailyBriefing()));
        }
        for (String topLevelRow : topLevelRows) {
            addSpecialRow(topLevelRow);
        }

        // FolderHierarchy.kt retains ancestors with matching descendants and keeps sibling subtrees together.
        // FolderListAdapter.java: the team's top level folder is pinned above the person's own (FolderHierarchy.kt).
        FolderHierarchy hierarchy = new FolderHierarchy(flatFolders.values(), team == null ? null : team.getRootTitle());
        Map<String, List<Feed>> matchingFeeds = new LinkedHashMap<>();
        Set<String> matchingFolders = new HashSet<>();
        for (Folder folder : hierarchy.getOrdered()) {
            List<Feed> activeFeeds = new ArrayList<>();
            Set<String> seenFeeds = new HashSet<>();
            for (String feedId : folder.feedIds) {
                Feed f = feeds.get(feedId);
                if (f == null || !seenFeeds.add(feedId)) continue;
                if (currentState == StateFilter.ALL ||
                        (currentState == StateFilter.SOME && (feedNeutCounts.containsKey(feedId) || feedPosCounts.containsKey(feedId))) ||
                        (currentState == StateFilter.BEST && feedPosCounts.containsKey(feedId)) ||
                        (currentState == StateFilter.SAVED && feedSavedCounts.containsKey(feedId)) ||
                        f.feedId.equals(lastFeedViewedId)) {
                    if (activeSearchQuery == null || f.title.toLowerCase().contains(activeSearchQuery.toLowerCase())) {
                        activeFeeds.add(f);
                    }
                }
            }
            String path = folder.flatName();
            matchingFeeds.put(path, activeFeeds);
            if (!activeFeeds.isEmpty() || path.equals(lastFolderViewed) ||
                    (currentState == StateFilter.ALL && activeSearchQuery == null)) matchingFolders.add(path);
        }
        for (Folder folder : hierarchy.visibleFolders(matchingFolders, closedFolders)) {
            String path = folder.flatName();
            List<Feed> activeFeeds = matchingFeeds.get(path);
            if (AppConstants.ROOT_FOLDER.equals(path)) {
                activeFolderChildren.set(getRootFolderIndex(), activeFeeds);
            } else {
                activeFolderNames.add(path);
                activeFolderChildren.add(activeFeeds);
                int neutral = 0;
                int positive = 0;
                for (String feedId : hierarchy.feedIds(path)) {
                    neutral += feedNeutCounts.getOrDefault(feedId, 0);
                    positive += feedPosCounts.getOrDefault(feedId, 0);
                }
                folderNeutCounts.add(neutral);
                folderPosCounts.add(positive);
            }
        }

        // sort feeds within each folder
        FeedListOrder feedListOrder = prefsRepo.getFeedListOrder();
        Comparator<Feed> feedComparator = Feed.getFeedListOrderComparator(feedListOrder);
        for (List<Feed> folderChildren : activeFolderChildren) {
            Collections.sort(folderChildren, feedComparator);
        }

        if ((tryFeed != null) && (getRootFolderIndex() >= 0)) {
            List<Feed> rootFolderChildren = activeFolderChildren.get(getRootFolderIndex());
            rootFolderChildren.remove(tryFeed);
            if ((activeSearchQuery == null) || (tryFeed.title.toLowerCase().contains(activeSearchQuery.toLowerCase()))) {
                rootFolderChildren.add(0, tryFeed);
            }
        }

        addSpecialRow(READ_STORIES_GROUP_KEY);
        if (prefsRepo.isEnableRowGlobalShared() && (currentState != StateFilter.SAVED)) addSpecialRow(GLOBAL_SHARED_STORIES_GROUP_KEY);
        if (prefsRepo.isEnableRowWidelyReadStories() && (currentState != StateFilter.SAVED)) addSpecialRow(WIDELY_READ_STORIES_GROUP_KEY);
        if (prefsRepo.isEnableRowLongReads() && (currentState != StateFilter.SAVED)) addSpecialRow(LONG_READS_GROUP_KEY);
        if (prefsRepo.isEnableRowGoodReads() && (currentState != StateFilter.SAVED)) addSpecialRow(GOOD_READS_GROUP_KEY);
        if (prefsRepo.isShowTimelessReads() && (currentState != StateFilter.SAVED)) addSpecialRow(TIMELESS_READS_GROUP_KEY);
        if ((currentState != StateFilter.SAVED)) addSpecialRow(ALL_SHARED_STORIES_GROUP_KEY);
        addSpecialRow(SAVED_SEARCHES_GROUP_KEY);
        addSpecialRow(SAVED_STORIES_GROUP_KEY);
        recountChildren();
    }

    /**
     * Add a special (non-folder) row to activeFolderNames and blank data to all lists indexed
     * from said list.
     */
    private void addSpecialRow(String specialRowName) {
        activeFolderNames.add(specialRowName);
        // FolderListAdapter.java can insert a preview before the root folder has loaded.
        activeFolderChildren.add(new ArrayList<Feed>());
        folderNeutCounts.add(0);
        folderPosCounts.add(0);
    }

    private void recountChildren() {
        if (activeFolderChildren == null) return;
        int newFeedCount = 0;
        newFeedCount += socialFeedsActive.size();
        if (currentState == StateFilter.SAVED) {
            // only count saved feeds if in saved mode, since the expectation is that we are
            // counting to detect a zero-feeds-in-this-mode situation
            newFeedCount += starredCountsByTag.size();
        }
        for (List<Feed> folder : activeFolderChildren) {
            newFeedCount += folder.size();
        }
        lastFeedCount = newFeedCount;
    }

    public synchronized void forceRecount() {
        recountFeeds();
        recountSocialFeeds();
        notifyDataSetChanged();
    }

    public synchronized void setTryFeed(@Nullable Feed tryFeed) {
        this.tryFeed = tryFeed;
        forceRecount();
    }

    public void reset() {
        notifyDataSetInvalidated();

        synchronized (this) {
            socialFeedsOrdered .clear();
            socialFeedsActive.clear();
            totalSocialNeutCount = 0;
            totalSocialPosiCount = 0;

            folders.clear();
            flatFolders.clear();
            team = null;
            safeClear(activeFolderNames);
            safeClear(activeFolderChildren);
            safeClear(folderNeutCounts);
            safeClear(folderPosCounts);

            feeds.clear();
            safeClear(feedNeutCounts);
            safeClear(feedPosCounts);
            totalNeutCount = 0;
            totalPosCount = 0;

            safeClear(savedSearches);
            safeClear(starredCountsByTag);
            savedStoriesTotalCount = 0;
            hasLoadedSavedStoriesCount = false;
            safeClear(closedFolders);

            notifyDataSetChanged();
        }
    }

// FolderListAdapter.java only exposes normal feed rows to feed-specific gesture actions.
public synchronized Feed getGestureFeed(int group, int child) {
    if (group < 0 || group >= activeFolderChildren.size() || child < 0 ||
            child >= activeFolderChildren.get(group).size() ||
            getChildType(group, child) != ChildType.FEED.ordinal()) return null;
    return activeFolderChildren.get(group).get(child);
}

    /** Get the cached Feed object for the feed at the given list location. */
    public synchronized Feed getFeed(int groupPosition, int childPosition) {
        if (groupPosition > activeFolderChildren.size()) return null;
        if (childPosition > activeFolderChildren.get(groupPosition).size()) return null;
        return activeFolderChildren.get(groupPosition).get(childPosition);
    }

    public synchronized boolean isTryFeed(int groupPosition, int childPosition) {
        Feed feed = getFeed(groupPosition, childPosition);
        return (tryFeed != null) && (feed != null) && feed.equals(tryFeed);
    }

    public Set<String> getAllFeedsForFolder(int groupPosition) {
        Folder folder = getGroupFolder(groupPosition);
        return folder == null ? Collections.emptySet() : new FolderHierarchy(flatFolders.values()).feedIds(folder.flatName());
    }

    public static Set<String> safeFolderFeedIds(@Nullable Folder folder) {
        if (folder == null || folder.feedIds == null) return Collections.emptySet();
        return new HashSet<>(folder.feedIds);
    }

    public synchronized boolean isValidGroupPosition(int groupPosition) {
        return activeFolderNames != null && groupPosition >= 0 && groupPosition < activeFolderNames.size();
    }

    /** Get the cached SocialFeed object for the feed at the given list location. */
    public SocialFeed getSocialFeed(int groupPosition, int childPosition) {
        return socialFeedsActive.get(childPosition);
    }

    /** Get the cached SavedSearch object at the given saved search list location. */
    public SavedSearch getSavedSearch(int childPosition) {
        return savedSearches.get(childPosition);
    }

	public synchronized void changeState(StateFilter state) {
		currentState = state;
        lastFeedViewedId = null; // clear when changing modes
        lastFolderViewed = null;
    }

    /**
     * Indicates that a folder is closed or not, so we can correctly display (or not) sub-folders.
     */
    public void setFolderClosed(String folderName, boolean closed) {
        // we get a flat name, but need to use a canonical name internally
        Folder folder = flatFolders.get(folderName);
        if (folder == null) return; // beat the cursors
        if (closed) {
            closedFolders.add(folder.flatName());
        } else {
            closedFolders.remove(folder.flatName());
        }
        // the logic to open/close sub-folders happens during recounts
        forceRecount();
    }

	@Override
	public boolean isChildSelectable(int groupPosition, int childPosition) {
		return true;
	}

    /*
     * These next five methods are used by the framework to decide which views can
     * be recycled when calling getChildView and getGroupView.
     */

	@Override
	public boolean hasStableIds() {
		return true;
	}

	@Override
	public int getGroupType(int groupPosition) {
        if (isRowGlobalSharedStories(groupPosition)) {
			return GroupType.GLOBAL_SHARED_STORIES.ordinal();
		} else if (isRowAllSharedStories(groupPosition)) {
            return GroupType.ALL_SHARED_STORIES.ordinal();
        } else if (isRowDailyBriefing(groupPosition)) {
            return GroupType.DAILY_BRIEFING.ordinal();
        } else if (isRowAllStories(groupPosition)) {
            return GroupType.ALL_STORIES.ordinal();
        } else if (isRowInfrequentStories(groupPosition)) {
            return GroupType.INFREQUENT_STORIES.ordinal();
        } else if (isRowWidelyReadStories(groupPosition)) {
            return GroupType.WIDELY_READ_STORIES.ordinal();
        } else if (isRowLongReads(groupPosition)) {
            return GroupType.LONG_READS.ordinal();
        } else if (isRowGoodReads(groupPosition)) {
            return GroupType.GOOD_READS.ordinal();
        } else if (isRowTimelessReads(groupPosition)) {
            return GroupType.TIMELESS_READS.ordinal();
        } else if (isRowReadStories(groupPosition)) {
            return GroupType.READ_STORIES.ordinal();
        } else if (isRowSavedSearches(groupPosition)) {
		    return GroupType.SAVED_SEARCHES.ordinal();
        } else if (isRowSavedStories(groupPosition)) {
            return GroupType.SAVED_STORIES.ordinal();
        } else {
			return GroupType.FOLDER.ordinal();
		}
	}

    @Override
	public int getChildType(int groupPosition, int childPosition) {
		if (isRowAllSharedStories(groupPosition)) {
			return ChildType.SOCIAL_FEED.ordinal();
        } else if (isRowSavedStories(groupPosition)) {
            return ChildType.SAVED_BY_TAG.ordinal();
		} else if (isRowSavedSearches(groupPosition)) {
		    return ChildType.SAVED_SEARCH.ordinal();
        } else if (isRowTimelessReads(groupPosition)) {
            return ChildType.TIMELESS_THEME.ordinal();
        } else {
			return ChildType.FEED.ordinal();
		}
	}

	@Override
	public int getGroupTypeCount() {
	    int c = GroupType.values().length;
        return c;
	}

	@Override
	public int getChildTypeCount() {
		return ChildType.values().length;
	}

    private void bindCountViews(View v, int neutCount, int posCount, boolean showNeutZero) {
        switch (currentState) {
            case SAVED:
                v.findViewById(R.id.row_foldersumneu).setVisibility(View.GONE);
                v.findViewById(R.id.row_foldersumpos).setVisibility(View.GONE);
                break;
            case BEST:
                v.findViewById(R.id.row_foldersumneu).setVisibility(View.GONE);
                v.findViewById(R.id.row_foldersumpos).setVisibility(View.VISIBLE);
                ((TextView) v.findViewById(R.id.row_foldersumpos)).setText(Integer.toString(posCount));
                break;
            default:
                if ((neutCount > 0) || showNeutZero) {
                    v.findViewById(R.id.row_foldersumneu).setVisibility(View.VISIBLE);
                } else {
                    v.findViewById(R.id.row_foldersumneu).setVisibility(View.GONE);
                }
                if (posCount == 0) {
                    v.findViewById(R.id.row_foldersumpos).setVisibility(View.GONE);
                } else {
                    v.findViewById(R.id.row_foldersumpos).setVisibility(View.VISIBLE);
                }
                ((TextView) v.findViewById(R.id.row_foldersumneu)).setText(Integer.toString(neutCount));
                ((TextView) v.findViewById(R.id.row_foldersumpos)).setText(Integer.toString(posCount));
                break;
        }
    }

    /**
     * Utility method to filter out and carp about negative unread counts.  These tend to indicate
     * a problem in the app or API, but are very confusing to users.
     */
    private int checkNegativeUnreads(int count) {
        if (count < 0) {
            Log.w(this.getClass().getName(), "Negative unread count found and rounded up to zero.");
            return 0;
        }
        return count;
    }

    public void safeClear(Collection c) {
        if (c != null) c.clear();
    }

    public void safeClear(Map m) {
        if (m != null) m.clear();
    }

    private boolean isDarkTheme() {
        PrefConstants.ThemeValue theme = prefsRepo.getResolvedTheme(context);
        return theme == PrefConstants.ThemeValue.DARK || theme == PrefConstants.ThemeValue.BLACK;
    }

    /** The person's team as the feed list last drew it, or null on no team (TeamMenuActions.kt). */
    @Nullable
    public synchronized com.newsblur.team.TeamState getTeam() {
        return team;
    }

    private int zeroForNull(Integer i) {
        if (i == null) return 0;
        return i;
    }

    public void setTextSize(float textSize) {
        this.textSize = textSize;
    }

    public void setSpacingStyle(SpacingStyle spacingStyle) {
        this.spacingStyle = spacingStyle;
    }

    public SessionDataSource buildSessionDataSource(Session activeSession) {
        return new SessionDataSource(activeSession, activeFolderNames, activeFolderChildren);
    }

    public SessionDataSource buildNextUnreadSessionDataSource(Session activeSession) {
        return new SessionDataSource(activeSession, activeFolderNames, activeFolderChildren, currentState, feedSavedCounts.keySet());
    }
}
