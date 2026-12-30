package com.newsblur.network.domain;

import com.google.gson.annotations.SerializedName;

import com.newsblur.domain.Feed;

public class AddFeedResponse extends NewsBlurResponse {
    
    @SerializedName("feed")
    public Feed feed;

    @SerializedName("requires_feed_auth")
    public boolean requiresFeedAuth;

    @SerializedName("feed_auth_allowed")
    public boolean feedAuthAllowed;

    @SerializedName("feed_auth_upgrade")
    public boolean feedAuthUpgrade;

    @SerializedName("new_feed_id")
    public String newFeedId;
    
}
