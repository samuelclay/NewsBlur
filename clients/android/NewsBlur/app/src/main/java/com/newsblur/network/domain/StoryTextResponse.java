package com.newsblur.network.domain;

import com.google.gson.annotations.SerializedName;

public class StoryTextResponse extends NewsBlurResponse {
	
	@SerializedName("original_text")
	public String originalText;

	// StoryTextResponse.java: the reader's Hide Text patterns removed text from originalText
	// (apps/analyzer/hidden_text.py). The key is absent otherwise.
	@SerializedName("has_hidden_text")
	public boolean hasHiddenText;
	
}
