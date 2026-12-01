package com.newsblur.network.domain;

import com.google.gson.annotations.SerializedName;
import com.newsblur.domain.Classifier;
import com.newsblur.domain.Feed;
import com.newsblur.domain.Story;
import com.newsblur.domain.UserProfile;

import java.util.List;
import java.util.Map;

public class StoriesResponse extends NewsBlurResponse {

    // StoriesResponse.java keeps hash-lookup read placeholders distinct from authoritative feed state.
    public transient boolean readStatusAuthoritative = true;

    @SerializedName("feed_id")
    public String feedId;

    @SerializedName("not_yet_fetched")
    public Boolean notYetFetched;

    @SerializedName("fetched_once")
    public Boolean fetchedOnce;

    @SerializedName("has_exception")
    public Boolean hasException;

    // some APIs (rivers) return many stories
    @SerializedName("stories")
    public Story[] stories;

    // other APIs (shares) return a single updated story
    @SerializedName("story")
    public Story story;

    @SerializedName("user_profiles")
    public UserProfile[] users;

    @SerializedName("classifiers")
    public Map<String, Classifier> classifiers;

    // some stories responses (like those from social feeds) also include feed data for non-subscribed feeds
    @SerializedName("feeds")
    public List<Feed> feeds;

    // responses for single feeds include some metadata related to the feed, not the stories
    @SerializedName("feed_tags")
    public String[][] feedTags;

    @SerializedName("feed_authors")
    public String[][] feedAuthors;

    // usernames of people who read team stories in this answer and have since left the team, by user id, so a "Read by"
    // can still name them (apps/reader/views.py team_former_readers). Absent for every account on no team.
    @SerializedName("team_former_readers")
    public Map<String, String> teamFormerReaders;

}
