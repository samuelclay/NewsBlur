package com.newsblur.util;

/**
 * Enum to represent story order within feeds/folders/globally
 * @author mark
 */
public enum StoryOrder {
    OLDEST("oldest"),
    NEWEST("newest"),
    // StoryOrder.java: the five relevance groups, for accounts with Premium Archive and up (relevance/RelevanceRules.kt).
    RELEVANCE("relevance");
    
    private String parameterValue;

    StoryOrder(String parameterValue) {
        this.parameterValue = parameterValue;
    }
    
    public String getParameterValue() {
        return parameterValue;
    }
}
