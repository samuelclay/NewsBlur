package com.newsblur.util

import androidx.annotation.StringRes
import com.newsblur.R
import com.newsblur.domain.Feed

/**
 * NotificationFrequency.kt: How often a site's notifications come (apps/notifications, notification_frequency): the
 * first new story of a quiet window at once, then the rest as one summary when the window ends. The control
 * (NotificationsAdapter.kt) shows only while one of the site's channels is on, reads the frequency the feed list gives
 * (Feed.java), and sends one only when the reader chooses another, with the site's channels and filter as they are.
 */
enum class NotificationFrequency(
    val value: String,
    @param:StringRes val label: Int,
    // NotificationFrequency.kt: one whole sentence under the choice; Immediately has none.
    @param:StringRes val note: Int?,
) {
    IMMEDIATELY("immediately", R.string.notification_frequency_immediately, null),
    HOUR_1("hour_1", R.string.notification_frequency_hour_1, R.string.notification_frequency_hour_1_note),
    HOUR_6("hour_6", R.string.notification_frequency_hour_6, R.string.notification_frequency_hour_6_note),
    HOUR_12("hour_12", R.string.notification_frequency_hour_12, R.string.notification_frequency_hour_12_note),
    HOUR_24("hour_24", R.string.notification_frequency_hour_24, R.string.notification_frequency_hour_24_note),
    ;

    companion object {
        /** The site's frequency as the feed list gives it: Immediately when it gives none, or one this app doesn't know. */
        fun of(feed: Feed): NotificationFrequency = entries.firstOrNull { it.value == feed.notificationFrequency } ?: IMMEDIATELY

        /** How often shows only while one of the site's channels is on. */
        fun shows(feed: Feed): Boolean = !feed.notificationTypes.isNullOrEmpty()

        /**
         * The reader chose an option: it is kept on the feed and returned to send (FeedUtils.updateFeedNotifications),
         * or null when it is the one already shown, which sends nothing. The channels and the filter are left as they are.
         */
        fun choose(
            feed: Feed,
            chosen: NotificationFrequency,
        ): String? {
            if (of(feed) == chosen) return null
            feed.notificationFrequency = chosen.value
            return chosen.value
        }
    }
}
