package com.newsblur.network.domain;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.Map.Entry;
import java.util.Set;

import android.util.Log;
import com.google.gson.Gson;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.newsblur.domain.CustomIcon;
import com.newsblur.domain.Feed;
import com.newsblur.domain.Folder;
import com.newsblur.domain.SavedSearch;
import com.newsblur.domain.SocialFeed;
import com.newsblur.domain.StarredCount;
import com.newsblur.util.AppConstants;

public class FeedFolderResponse {
    
    /** Helper variables so users of the parser can pass along instrumentation. */
    public long connTime;
    public long readTime;
    public long parseTime;
	
    public Set<Folder> folders;
	public Set<Feed> feeds;
	public Set<SocialFeed> socialFeeds;
    public Set<StarredCount> starredCounts;
    public Set<SavedSearch> savedSearches;
    public Map<String, CustomIcon> folderIcons;
    public Map<String, CustomIcon> feedIcons;
	
	public boolean isAuthenticated;
    public boolean isPremium;
    public boolean isArchive;
    public boolean isArchiveExtra;
    public boolean isPro;
    public long premiumExpire;
    // This month's usage credits as the server sent them (usage_credits, and ai_credits for older
    // builds, see AiCredits.kt), or null from a server without credits.
    public CreditsEnvelope credits;
    public boolean isStaff;
    // FeedFolderResponse.java: whether the server wants the organize growth prompt shown (apps/reader/views.py
    // organize_prompt_due), which OrganizePrompt.kt shows once over the feed list.
    public boolean organizePromptDue;
	public int starredCount;
    public Boolean storyClustering;
    public String clusterMode;
    public boolean clusterMarkRead;
    public String language = "auto";
    /** FeedFolderResponse.java keeps the raw preferences for ListenPreferences.kt's lenient parsing. */
    public JsonObject preferences;
    /** FeedFolderResponse.java keeps per-feed/folder layout and style overrides from user_profile.view_settings. */
    public JsonObject viewSettings;

    public String shareExtToken;

    /** The person's team, from the feed list's team keys, or null on no team (TeamState.kt). */
    public com.newsblur.team.TeamState teamState;

    /** The team plan the person is on, from user_profile's team fields (TeamBilling.kt TeamPlanViewer). */
    public com.newsblur.team.TeamPlanViewer teamPlanViewer = com.newsblur.team.TeamPlanViewer.from(null);
	
	public FeedFolderResponse(String json, Gson gson) {
        long startTime = System.currentTimeMillis();

		JsonObject asJsonObject = JsonParser.parseString(json).getAsJsonObject();

        this.isAuthenticated = asJsonObject.get("authenticated").getAsBoolean();
        com.newsblur.network.FolderPath.setSupported(asJsonObject.has("folder_paths_supported") &&
                asJsonObject.get("folder_paths_supported").getAsBoolean());
        if (asJsonObject.has("is_staff")) {
            this.isStaff = asJsonObject.get("is_staff").getAsBoolean();
        }
        if (asJsonObject.has("organize_prompt_due") && !asJsonObject.get("organize_prompt_due").isJsonNull()) {
            this.organizePromptDue = asJsonObject.get("organize_prompt_due").getAsBoolean();
        }
        if (asJsonObject.has("share_ext_token")) {
            this.shareExtToken = asJsonObject.get("share_ext_token").getAsString();
        }

        JsonElement userProfile = asJsonObject.get("user_profile");
        if (userProfile != null) {
            JsonObject profile = (JsonObject) userProfile;
            this.isPremium = profile.get("is_premium").getAsBoolean();
            this.teamPlanViewer = com.newsblur.team.TeamPlanViewer.from(profile);
            this.premiumExpire = profile.get("premium_expire").getAsLong();
            if (profile.has("is_archive")) {
                this.isArchive = profile.get("is_archive").getAsBoolean();
            }
            if (profile.has("is_archive_extra")) {
                this.isArchiveExtra = profile.get("is_archive_extra").getAsBoolean();
            }
            if (profile.has("is_pro")) {
                this.isPro = profile.get("is_pro").getAsBoolean();
            }
            CreditsPayload usageCredits = null;
            CreditsPayload legacyCredits = null;
            if (profile.has("usage_credits") && profile.get("usage_credits").isJsonObject()) {
                usageCredits = gson.fromJson(profile.get("usage_credits"), CreditsPayload.class);
            }
            if (profile.has("ai_credits") && profile.get("ai_credits").isJsonObject()) {
                legacyCredits = gson.fromJson(profile.get("ai_credits"), CreditsPayload.class);
            }
            CreditsEnvelope credits = new CreditsEnvelope(usageCredits, legacyCredits);
            if (credits.resolve() != null) {
                this.credits = credits;
            }
            if (profile.has("preferences")) {
                JsonObject preferences = parsePreferences(profile.get("preferences"));
                this.preferences = preferences;
                if (preferences != null && preferences.has("language") && !preferences.get("language").isJsonNull()) {
                    this.language = preferences.get("language").getAsString();
                }
                if (preferences != null && preferences.has("story_clustering")) {
                    this.storyClustering = preferences.get("story_clustering").getAsBoolean();
                }
                if (preferences != null && preferences.has("cluster_mode")) {
                    this.clusterMode = preferences.get("cluster_mode").getAsString();
                }
                if (preferences != null && preferences.has("cluster_mark_read") &&
                        !preferences.get("cluster_mark_read").isJsonNull()) {
                    this.clusterMarkRead = preferences.get("cluster_mark_read").getAsBoolean();
                }
            }
            if (profile.has("view_settings")) {
                this.viewSettings = parsePreferences(profile.get("view_settings"));
            }
        }

		JsonElement starredCountElement = asJsonObject.get("starred_count");
		if(starredCountElement != null) {
			starredCount = gson.fromJson(starredCountElement, int.class);
		}

        folders = new HashSet<Folder>();
        JsonArray jsonFoldersArray = (JsonArray) asJsonObject.get("folders");
        // recursively parse folders
		parseFolderArray(new ArrayList<String>(0), null, jsonFoldersArray);
		
		// Inconsistent server response here. When user has no feeds we get an empty array, otherwise an object
		JsonElement feedsElement = asJsonObject.get("feeds");
		feeds = new HashSet<Feed>();
		if(feedsElement instanceof JsonObject) {
			JsonObject feedsObject = (JsonObject) asJsonObject.get("feeds");
			if(feedsObject != null) {
				Set<Entry<String, JsonElement>> entrySet = feedsObject.entrySet();
				Iterator<Entry<String, JsonElement>> iterator = entrySet.iterator();
				while(iterator.hasNext()) {
					Entry<String, JsonElement> feedElement = iterator.next();
					Feed feed = gson.fromJson(feedElement.getValue(), Feed.class);
					feeds.add(feed);
				}
			}
		} // else server sent back '"feeds": []' 
		
		socialFeeds = new HashSet<SocialFeed>();
		JsonArray socialFeedsArray = (JsonArray) asJsonObject.get("social_feeds");
		if(socialFeedsArray != null) {
			for(int i=0;i<socialFeedsArray.size();i++) {
				JsonElement jsonElement = socialFeedsArray.get(i);
				SocialFeed socialFeed = gson.fromJson(jsonElement, SocialFeed.class);
				socialFeeds.add(socialFeed);
			}
		}
        
        // sometimes the API won't declare the top-level/root folder, but most of the
        // codebase expects it to exist.  Declare it as empty if missing.
        Folder emptyRootFolder = new Folder();
        emptyRootFolder.name = AppConstants.ROOT_FOLDER;
        // equality is based on folder name, so contains() will work
        if (!folders.contains(emptyRootFolder)) {
            folders.add(emptyRootFolder);
            Log.d( this.getClass().getName(), "root folder was missing.  added it.");
        } 

        starredCounts = new HashSet<StarredCount>();
        JsonArray starredCountsArray = (JsonArray) asJsonObject.get("starred_counts");
        if (starredCountsArray != null) {
            for (int i=0; i<starredCountsArray.size(); i++) {
                JsonElement jsonElement = starredCountsArray.get(i);
                StarredCount sc = gson.fromJson(jsonElement, StarredCount.class);
                starredCounts.add(sc);
            }
        }

        savedSearches = new HashSet<>();
        JsonArray savedSearchesArray = (JsonArray) asJsonObject.get("saved_searches");
        if (savedSearchesArray != null) {
            for (int i=0; i<savedSearchesArray.size(); i++) {
                JsonElement jsonElement = savedSearchesArray.get(i);
                SavedSearch savedSearch = gson.fromJson(jsonElement, SavedSearch.class);
                savedSearches.add(savedSearch);
            }
        }

        // Parse custom folder icons
        folderIcons = new HashMap<>();
        JsonElement folderIconsElement = asJsonObject.get("folder_icons");
        if (folderIconsElement != null && folderIconsElement.isJsonObject()) {
            JsonObject folderIconsObj = folderIconsElement.getAsJsonObject();
            for (Entry<String, JsonElement> entry : folderIconsObj.entrySet()) {
                CustomIcon icon = gson.fromJson(entry.getValue(), CustomIcon.class);
                if (icon != null && icon.isValid()) {
                    folderIcons.put(entry.getKey(), icon);
                }
            }
        }

        // Parse custom feed icons
        feedIcons = new HashMap<>();
        JsonElement feedIconsElement = asJsonObject.get("feed_icons");
        if (feedIconsElement != null && feedIconsElement.isJsonObject()) {
            JsonObject feedIconsObj = feedIconsElement.getAsJsonObject();
            for (Entry<String, JsonElement> entry : feedIconsObj.entrySet()) {
                CustomIcon icon = gson.fromJson(entry.getValue(), CustomIcon.class);
                if (icon != null && icon.isValid()) {
                    feedIcons.put(entry.getKey(), icon);
                }
            }
        }

        // FeedFolderResponse.java: the team keys are read apart from everything above, so a team key the app can't
        // read leaves the person's own feed list as it is.
        try {
            this.teamState = com.newsblur.team.TeamState.fromFeedList(asJsonObject);
        } catch (RuntimeException e) {
            Log.w(this.getClass().getName(), "could not read the feed list's team keys", e);
            this.teamState = null;
        }

        parseTime = System.currentTimeMillis() - startTime;
        com.newsblur.network.FolderPath.setFolders(folders);
	}

    private JsonObject parsePreferences(JsonElement preferencesElement) {
        if (preferencesElement == null || preferencesElement.isJsonNull()) {
            return null;
        }

        if (preferencesElement.isJsonObject()) {
            return preferencesElement.getAsJsonObject();
        }

        if (preferencesElement.isJsonPrimitive() && preferencesElement.getAsJsonPrimitive().isString()) {
            try {
                JsonElement parsedElement = JsonParser.parseString(preferencesElement.getAsString());
                if (parsedElement != null && parsedElement.isJsonObject()) {
                    return parsedElement.getAsJsonObject();
                }
            } catch (Exception e) {
                Log.w(this.getClass().getName(), "Could not parse user preferences JSON", e);
            }
        }

        return null;
    }
	
	/**
     * Parses a folder, which is a list of feeds and/or more folders.
     *
     * @param parentNames folder that surrounded this folder.
     * @param name the name of this folder or null if root.
     * @param arrayValue the contents to be parsed.
     */
    private void parseFolderArray(List<String> parentNames, String name, JsonArray arrayValue) {
        if (name == null) name = AppConstants.ROOT_FOLDER;
        List<String> children = new ArrayList<String>();
		List<String> feedIds = new ArrayList<String>();
		for (JsonElement jsonElement : arrayValue) {
            // a folder array contains either feed IDs or nested folder objects
			if(jsonElement.isJsonPrimitive()) {
				feedIds.add(jsonElement.getAsString());
			} else if (jsonElement.isJsonObject()) {
                // if it wasn't a feed ID, it is a nested folder object
                Set<Entry<String, JsonElement>> entrySet = ((JsonObject) jsonElement).entrySet();
                // recurse - nested folders are just objects with (usually one) field named for the folder
                // that is a list of contained feeds or additional folders
                for (Entry<String, JsonElement> next : entrySet) {
                    String nextName = next.getKey();
                    children.add(nextName);
                    List<String> appendedParentList = new ArrayList<String>(parentNames);
                    appendedParentList.add(name);
                    parseFolderArray(appendedParentList, nextName, (JsonArray) next.getValue());
                }
			} else {
                Log.w( this.getClass().getName(), "folder had null or malformed child: " + name);
            }
		}
        Folder folder = new Folder();
        folder.name = name;
        folder.parents = parentNames;
        folder.children = children;
        folder.feedIds = feedIds;
        folders.add(folder);
	}

}
