package com.newsblur.util

import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import com.newsblur.R
import java.net.URLEncoder

/**
 * StoryButtons.kt lists the buttons under a story in reading_item_actions.xml. Each one can be hidden
 * from Settings, and the choice syncs with the web and iOS through the server's show_sideoption prefs.
 * They are listed in the order a story draws them. The web also has Related, which opens stories related to
 * the one being read; this app has no such screen, so it has no Related button.
 */
enum class StoryButton(
    val prefKey: String,
    /** The button's own glyph (reading_item_actions.xml and ReadingItemFragment.kt), so ReaderStyleSheet.kt can show it. */
    @param:DrawableRes val icon: Int,
) {
    EMAIL("show_sideoption_email", R.drawable.ic_story_email),
    TRAIN("show_sideoption_train", R.drawable.ic_feed_train),
    SAVE("show_sideoption_save", R.drawable.ic_saved),
    SHARE("show_sideoption_share", R.drawable.ic_share),
    ASK_AI("show_sideoption_ask_ai", R.drawable.ic_ask_ai),
    LISTEN("show_sideoption_listen", R.drawable.ic_listen),
    ;

    fun availableFor(feedId: String?): Boolean = this != TRAIN || feedId != "0"

    companion object {
        val prefKeys: Set<String> = entries.map { it.prefKey }.toSet()

        fun forPrefKey(key: String): StoryButton? = entries.firstOrNull { it.prefKey == key }
    }
}

/**
 * StoryButtons.kt: the services a story can be sent to, in the web's order (assetmodel.js
 * third_party_sharing_services). Each is a button under the story once its account preference
 * story_share_<key> is on; all are off until a reader turns them on. Brand names are not translated, so they
 * are [label]s, while the three that are plain words have a [title]. Two of the web's services are left out
 * here: Pocket shut down in 2025, and Delicious no longer has a page to save to that answers over https. A
 * preference stored for either is never read, so neither can draw a button.
 */
enum class StorySharingService(
    val key: String,
    @param:DrawableRes val icon: Int,
    val label: String? = null,
    @param:StringRes val title: Int = 0,
) {
    COPY_URL("copyurl", R.drawable.story_share_copyurl, title = R.string.story_share_copy_url),
    COPY_TEXT("copytext", R.drawable.story_share_copytext, title = R.string.story_share_copy_text),
    PRINT("print", R.drawable.story_share_print, title = R.string.story_share_print),
    FACEBOOK("facebook", R.drawable.story_share_facebook, "Facebook"),
    TWITTER("twitter", R.drawable.story_share_twitter, "X / Twitter"),
    REDDIT("reddit", R.drawable.story_share_reddit, "Reddit"),
    TUMBLR("tumblr", R.drawable.story_share_tumblr, "Tumblr"),
    BLOGGER("blogger", R.drawable.story_share_blogger, "Blogger"),
    PINBOARD("pinboard", R.drawable.story_share_pinboard, "Pinboard"),
    RAINDROP("raindrop", R.drawable.story_share_raindrop, "Raindrop"),
    WHATSAPP("whatsapp", R.drawable.story_share_whatsapp, "WhatsApp"),
    BLUESKY("bluesky", R.drawable.story_share_bluesky, "Bluesky"),
    MASTODON("mastodon", R.drawable.story_share_mastodon, "Mastodon"),
    PINTEREST("pinterest", R.drawable.story_share_pinterest, "Pinterest"),
    BUFFER("buffer", R.drawable.story_share_buffer, "Buffer"),
    DIIGO("diigo", R.drawable.story_share_diigo, "Diigo"),
    EVERNOTE("evernote", R.drawable.story_share_evernote, "Evernote"),
    INSTAPAPER("instapaper", R.drawable.story_share_instapaper, "Instapaper"),
    LIVEJOURNAL("livejournal", R.drawable.story_share_livejournal, "LiveJournal"),
    FLIPBOARD("flipboard", R.drawable.story_share_flipboard, "Flipboard"),
    LINE("lineme", R.drawable.story_share_lineme, "Line.me"),
    HACKER_NEWS("hackernews", R.drawable.story_share_hackernews, "Hacker News"),
    TELEGRAM("telegram", R.drawable.story_share_telegram, "Telegram"),
    LINKEDIN("linkedin", R.drawable.story_share_linkedin, "LinkedIn"),
    READWISE("readwise", R.drawable.story_share_readwise, "Readwise"),
    WALLABAG("wallabag", R.drawable.story_share_wallabag, "Wallabag"),
    ;

    val prefKey: String get() = "story_share_$key"

    /**
     * The page that sends a story to this service, built as the web builds it (reader.js send_story_to_<key>).
     * Null for Copy URL, Copy Text and Print, which ReadingItemFragment.kt does itself.
     */
    fun shareUrl(
        storyTitle: String,
        permalink: String,
        tags: List<String>,
    ): String? {
        val url = encode(permalink)
        val title = encode(storyTitle)
        val tagged = encode(tags.joinToString(", "))
        return when (this) {
            COPY_URL, COPY_TEXT, PRINT -> null
            FACEBOOK -> "https://www.facebook.com/sharer/sharer.php?u=$url&t=$title"
            TWITTER -> "https://x.com/intent/post?text=$title&url=$url&via=NewsBlur"
            REDDIT -> "https://www.reddit.com/submit?url=$url&title=$title"
            TUMBLR -> "https://www.tumblr.com/share?v=3&u=$url&t=$title"
            BLOGGER -> "https://www.blogger.com/blog-this.g?n=$title&source=newsblur&b=$url"
            PINBOARD -> "https://pinboard.in/add?url=$url&title=$title&tags=$tagged"
            RAINDROP -> "https://app.raindrop.io/add?link=$url&title=$title&tags=$tagged"
            WHATSAPP -> "https://api.whatsapp.com/send?text=$title%20$url"
            BLUESKY -> "https://bsky.app/intent/compose?text=$title%20$url"
            MASTODON -> "https://mastodon.social/share?text=$title%20$url"
            PINTEREST -> "https://www.pinterest.com/pin/find/?url=$url"
            BUFFER -> "https://bufferapp.com/add?source=newsblur&url=$url&text=$title"
            DIIGO -> "https://www.diigo.com/post?url=$url&title=$title&tags=$tagged"
            EVERNOTE -> "https://www.evernote.com/clip.action?url=$url&title=$title&tags=$tagged"
            INSTAPAPER -> "https://www.instapaper.com/edit?url=$url&title=$title"
            // The web's link is plain http; the same page answers over https, so a story is never sent in the clear.
            LIVEJOURNAL -> "https://www.livejournal.com/update.bml?subject=$title&event=$url"
            FLIPBOARD -> "https://share.flipboard.com/bookmarklet/popout?v=2&title=$title&url=$url"
            LINE -> "https://social-plugins.line.me/lineit/share?url=$url"
            HACKER_NEWS -> "https://news.ycombinator.com/submitlink?t=$title&u=$url"
            TELEGRAM -> "https://telegram.me/share/url?url=$url&text=$title"
            LINKEDIN -> "https://www.linkedin.com/sharing/share-offsite/?url=$url"
            READWISE -> "https://readwise.io/save?url=$url&title=$title"
            WALLABAG -> "https://app.wallabag.it/bookmarklet?url=$url"
        }
    }

    companion object {
        val prefKeys: Set<String> = entries.map { it.prefKey }.toSet()

        /** Escapes as the web's encodeURIComponent does: a space is %20, never a plus sign. */
        private fun encode(value: String): String = URLEncoder.encode(value, "UTF-8").replace("+", "%20")
    }
}

object StoryButtonLayout {
    /** StoryButtons.kt keeps up to four actions on one row, then wraps after the third. */
    private const val SPLIT_COUNT = 5
    private const val FIRST_ROW_WHEN_SPLIT = 3

    /** ReaderStyleSheet.kt can open from Main without a particular story or feed. */
    fun hasActions(
        behavior: MarkStoryReadBehavior,
        feedSet: FeedSet?,
        feedId: String?,
        isOn: (String) -> Boolean,
    ): Boolean =
        showsReadButton(behavior, feedSet) ||
            StoryButton.entries.any { it.availableFor(feedId) && isOn(it.prefKey) } ||
            StorySharingService.prefKeys.any(isOn)

    private fun showsReadButton(
        behavior: MarkStoryReadBehavior,
        feedSet: FeedSet?,
    ): Boolean = behavior == MarkStoryReadBehavior.MANUALLY && feedSet?.canMarkStoryRead() != false

    /**
     * [perRow] is set when the buttons show no names: they are then small squares, and each row takes as many
     * as fit instead of three.
     */
    fun <T> rows(
        visible: List<T>,
        readButton: T,
        behavior: MarkStoryReadBehavior,
        feedSet: FeedSet,
        perRow: Int? = null,
    ): List<List<T>> {
        val buttons = if (showsReadButton(behavior, feedSet)) listOf(readButton) + visible else visible
        return when {
            buttons.isEmpty() -> emptyList()
            perRow != null -> buttons.chunked(perRow.coerceAtLeast(1))
            buttons.size >= SPLIT_COUNT -> buttons.chunked(FIRST_ROW_WHEN_SPLIT)
            else -> listOf(buttons)
        }
    }
}
