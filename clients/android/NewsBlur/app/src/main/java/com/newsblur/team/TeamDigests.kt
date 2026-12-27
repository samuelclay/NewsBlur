package com.newsblur.team

import androidx.annotation.StringRes
import com.google.gson.JsonArray
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.annotations.SerializedName
import com.newsblur.R
import com.newsblur.team.TeamRequests.Request
import java.net.URI
import java.util.Locale

/**
 * TeamDigests.kt: Step 20 (Digests and reports) Android models, JSON parsers, pure validation and
 * formatting rules (TeamDigestRules), and request builders (TeamDigestRequests) matching
 * apps/team/branding.py, apps/team/digests.py, apps/team/team_briefing.py, apps/team/reports.py,
 * apps/team/publishing.py, and apps/team/views.py. Rendered by TeamDigestsViews.kt.
 */

// ===== Branding & Enterprise White Label =====

data class TeamBranding(
    @SerializedName("logo_url") val logoUrl: String = "",
    @SerializedName("accent_color") val accentColor: String = TeamDigestRules.DEFAULT_ACCENT_COLOR,
    @SerializedName("sender_name") val senderName: String = "",
    @SerializedName("white_label") val whiteLabel: Boolean = false,
    @SerializedName("white_label_active") val whiteLabelActive: Boolean = false,
    @SerializedName("white_label_eligible") val whiteLabelEligible: Boolean = false,
    @SerializedName("can_edit") val canEdit: Boolean = false,
) {
    val hasLogo: Boolean get() = logoUrl.isNotBlank()
    val hasUploadedLogo: Boolean get() = logoUrl.startsWith("data:image/", ignoreCase = true)

    fun toDraft(): TeamBrandingDraft =
        TeamBrandingDraft(
            logoUrl = if (hasUploadedLogo) null else logoUrl,
            clearLogo = false,
            accentColor = accentColor,
            senderName = senderName,
            whiteLabel = whiteLabel && whiteLabelEligible,
        )

    companion object {
        fun fromJson(obj: JsonObject?): TeamBranding? {
            if (obj == null) return null
            if (!obj.has("accent_color") && !obj.has("white_label") && !obj.has("logo_url") && !obj.has("can_edit")) {
                return null
            }
            val accent =
                TeamDigestRules.normalizeHexColor(obj.digestString("accent_color"))
                    ?: TeamDigestRules.DEFAULT_ACCENT_COLOR
            return TeamBranding(
                logoUrl = obj.digestString("logo_url").orEmpty(),
                accentColor = accent,
                senderName = obj.digestString("sender_name").orEmpty(),
                whiteLabel = obj.digestBool("white_label", false),
                whiteLabelActive = obj.digestBool("white_label_active", false),
                whiteLabelEligible = obj.digestBool("white_label_eligible", false),
                canEdit = obj.digestBool("can_edit", false),
            )
        }

        fun fromBody(body: JsonObject?): TeamBranding? = fromJson(body?.get("branding") as? JsonObject)
    }
}

data class TeamBrandingDraft(
    // Null leaves an existing uploaded logo untouched; empty string clears a URL logo.
    val logoUrl: String? = null,
    val clearLogo: Boolean = false,
    val accentColor: String = TeamDigestRules.DEFAULT_ACCENT_COLOR,
    val senderName: String = "",
    val whiteLabel: Boolean = false,
)

// ===== Scheduled Email Digests =====

data class TeamDigestRecipient(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("email") val email: String = "",
    @SerializedName("name") val name: String = "",
    @SerializedName("unsubscribed") val unsubscribed: Boolean = false,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamDigestRecipient? {
            if (obj == null) return null
            val email = obj.digestString("email") ?: return null
            return TeamDigestRecipient(
                id = obj.digestLong("id") ?: 0L,
                email = email,
                name = obj.digestString("name").orEmpty(),
                unsubscribed = obj.digestBool("unsubscribed", false),
            )
        }
    }
}

data class TeamDigest(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("name") val name: String = "",
    @SerializedName("folder_id") val folderId: Long? = null,
    @SerializedName("folder_title") val folderTitle: String? = null,
    @SerializedName("layout") val layout: String = TeamDigestRules.LAYOUT_MAGAZINE,
    @SerializedName("cadence") val cadence: String = TeamDigestRules.CADENCE_WEEKLY,
    @SerializedName("send_day") val sendDay: Int = 0,
    @SerializedName("send_hour") val sendHour: Int = 8,
    @SerializedName("timezone") val timezone: String = "UTC",
    @SerializedName("max_stories") val maxStories: Int = 20,
    @SerializedName("intro_note") val introNote: String = "",
    @SerializedName("include_ai_summary") val includeAiSummary: Boolean = false,
    @SerializedName("track_opens_clicks") val trackOpensClicks: Boolean = true,
    @SerializedName("enabled") val enabled: Boolean = true,
    @SerializedName("recipients") val recipients: List<TeamDigestRecipient> = emptyList(),
    @SerializedName("active_recipient_count") val activeRecipientCount: Int = 0,
    @SerializedName("last_sent_at") val lastSentAt: Long? = null,
    @SerializedName("last_send_id") val lastSendId: Long? = null,
    @SerializedName("send_count") val sendCount: Int = 0,
) {
    val unsubscribedCount: Int get() = recipients.count { it.unsubscribed }

    fun toDraft(): TeamDigestDraft =
        TeamDigestDraft(
            digestId = id.takeIf { it > 0L },
            name = name,
            folderId = folderId,
            layout = layout,
            cadence = cadence,
            sendDay = sendDay,
            sendHour = sendHour,
            timezone = timezone,
            maxStories = maxStories,
            introNote = introNote,
            includeAiSummary = includeAiSummary || layout == TeamDigestRules.LAYOUT_EXECUTIVE,
            trackOpensClicks = trackOpensClicks,
            enabled = enabled,
            recipientsText = TeamDigestRules.formatRecipientsForInput(recipients),
        )

    companion object {
        fun fromJson(obj: JsonObject?): TeamDigest? {
            if (obj == null) return null
            val id = obj.digestLong("id") ?: return null
            val recipients =
                (obj.get("recipients") as? JsonArray)
                    ?.mapNotNull { TeamDigestRecipient.fromJson(it as? JsonObject) }
                    .orEmpty()
            val activeCount = obj.digestInt("active_recipient_count") ?: recipients.count { !it.unsubscribed }
            return TeamDigest(
                id = id,
                name = obj.digestString("name").orEmpty(),
                folderId = obj.digestLong("folder_id"),
                folderTitle = obj.digestString("folder_title"),
                layout = obj.digestString("layout") ?: TeamDigestRules.LAYOUT_MAGAZINE,
                cadence = obj.digestString("cadence") ?: TeamDigestRules.CADENCE_WEEKLY,
                sendDay = obj.digestInt("send_day") ?: 0,
                sendHour = obj.digestInt("send_hour") ?: 8,
                timezone = obj.digestString("timezone") ?: "UTC",
                maxStories = obj.digestInt("max_stories") ?: 20,
                introNote = obj.digestString("intro_note").orEmpty(),
                includeAiSummary = obj.digestBool("include_ai_summary", false),
                trackOpensClicks = obj.digestBool("track_opens_clicks", true),
                enabled = obj.digestBool("enabled", true),
                recipients = recipients,
                activeRecipientCount = activeCount,
                lastSentAt = obj.digestLong("last_sent_at"),
                lastSendId = obj.digestLong("last_send_id"),
                sendCount = obj.digestInt("send_count") ?: 0,
            )
        }

        fun listFrom(body: JsonObject?): List<TeamDigest> =
            (body?.get("digests") as? JsonArray)?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamDigestsPayload(
    val digests: List<TeamDigest>,
    val branding: TeamBranding?,
) {
    companion object {
        fun from(body: JsonObject?): TeamDigestsPayload? {
            if (body == null) return null
            if (!body.has("digests") && !body.has("branding")) return null
            return TeamDigestsPayload(
                digests = TeamDigest.listFrom(body),
                branding = TeamBranding.fromBody(body),
            )
        }
    }
}

data class TeamDigestDraft(
    val digestId: Long? = null,
    val name: String = "",
    val folderId: Long? = null,
    val layout: String = TeamDigestRules.LAYOUT_MAGAZINE,
    val cadence: String = TeamDigestRules.CADENCE_WEEKLY,
    val sendDay: Int = 0,
    val sendHour: Int = 8,
    val timezone: String = "UTC",
    val maxStories: Int = 20,
    val introNote: String = "",
    val includeAiSummary: Boolean = false,
    val trackOpensClicks: Boolean = true,
    val enabled: Boolean = true,
    val recipientsText: String = "",
)

data class TeamDigestPreview(
    @SerializedName("html") val html: String = "",
    @SerializedName("plain") val plain: String = "",
    @SerializedName("story_count") val storyCount: Int = 0,
    @SerializedName("ai_summary") val aiSummary: String = "",
) {
    companion object {
        fun from(body: JsonObject?): TeamDigestPreview? {
            if (body == null) return null
            if (!body.has("html") && !body.has("plain")) return null
            return TeamDigestPreview(
                html = body.digestStringAllowEmpty("html").orEmpty(),
                plain = body.digestStringAllowEmpty("plain").orEmpty(),
                storyCount = body.digestInt("story_count") ?: 0,
                aiSummary = body.digestString("ai_summary").orEmpty(),
            )
        }
    }
}

data class TeamDigestSendSummary(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("subject") val subject: String = "",
    @SerializedName("story_count") val storyCount: Int = 0,
    @SerializedName("recipient_count") val recipientCount: Int = 0,
    @SerializedName("sent_at") val sentAt: Long? = null,
) {
    companion object {
        fun fromBody(body: JsonObject?): TeamDigestSendSummary? {
            val obj = body?.get("send") as? JsonObject ?: return null
            return TeamDigestSendSummary(
                id = obj.digestLong("id") ?: 0L,
                subject = obj.digestString("subject").orEmpty(),
                storyCount = obj.digestInt("story_count") ?: 0,
                recipientCount = obj.digestInt("recipient_count") ?: 0,
                sentAt = obj.digestLong("sent_at"),
            )
        }
    }
}

data class TeamDigestStatSend(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("subject") val subject: String = "",
    @SerializedName("sent_at") val sentAt: Long? = null,
    @SerializedName("story_count") val storyCount: Int = 0,
    @SerializedName("recipient_count") val recipientCount: Int = 0,
    @SerializedName("opens") val opens: Int = 0,
    @SerializedName("unique_opens") val uniqueOpens: Int = 0,
    @SerializedName("open_rate") val openRate: Double = 0.0,
    @SerializedName("clicks") val clicks: Int = 0,
    @SerializedName("unique_clicks") val uniqueClicks: Int = 0,
    @SerializedName("click_rate") val clickRate: Double = 0.0,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamDigestStatSend? {
            if (obj == null) return null
            val id = obj.digestLong("id") ?: return null
            return TeamDigestStatSend(
                id = id,
                subject = obj.digestString("subject").orEmpty(),
                sentAt = obj.digestLong("sent_at"),
                storyCount = obj.digestInt("story_count") ?: 0,
                recipientCount = obj.digestInt("recipient_count") ?: 0,
                opens = obj.digestInt("opens") ?: 0,
                uniqueOpens = obj.digestInt("unique_opens") ?: 0,
                openRate = obj.digestDouble("open_rate") ?: 0.0,
                clicks = obj.digestInt("clicks") ?: 0,
                uniqueClicks = obj.digestInt("unique_clicks") ?: 0,
                clickRate = obj.digestDouble("click_rate") ?: 0.0,
            )
        }
    }
}

data class TeamDigestStatRecipient(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("email") val email: String = "",
    @SerializedName("name") val name: String = "",
    @SerializedName("unsubscribed") val unsubscribed: Boolean = false,
    @SerializedName("opens") val opens: Int = 0,
    @SerializedName("clicks") val clicks: Int = 0,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamDigestStatRecipient? {
            if (obj == null) return null
            val email = obj.digestString("email") ?: return null
            return TeamDigestStatRecipient(
                id = obj.digestLong("id") ?: 0L,
                email = email,
                name = obj.digestString("name").orEmpty(),
                unsubscribed = obj.digestBool("unsubscribed", false),
                opens = obj.digestInt("opens") ?: 0,
                clicks = obj.digestInt("clicks") ?: 0,
            )
        }
    }
}

data class TeamDigestStats(
    @SerializedName("digest_id") val digestId: Long = 0L,
    @SerializedName("name") val name: String = "",
    @SerializedName("track_opens_clicks") val trackOpensClicks: Boolean = true,
    @SerializedName("sends") val sends: List<TeamDigestStatSend> = emptyList(),
    @SerializedName("recipients") val recipients: List<TeamDigestStatRecipient> = emptyList(),
) {
    companion object {
        fun fromBody(body: JsonObject?): TeamDigestStats? {
            val obj = body?.get("stats") as? JsonObject ?: return null
            val digestId = obj.digestLong("digest_id") ?: return null
            return TeamDigestStats(
                digestId = digestId,
                name = obj.digestString("name").orEmpty(),
                trackOpensClicks = obj.digestBool("track_opens_clicks", true),
                sends =
                    (obj.get("sends") as? JsonArray)
                        ?.mapNotNull { TeamDigestStatSend.fromJson(it as? JsonObject) }
                        .orEmpty(),
                recipients =
                    (obj.get("recipients") as? JsonArray)
                        ?.mapNotNull { TeamDigestStatRecipient.fromJson(it as? JsonObject) }
                        .orEmpty(),
            )
        }
    }
}

// ===== AI Daily Team Briefing =====

data class TeamBriefingSettings(
    @SerializedName("enabled") val enabled: Boolean = false,
    @SerializedName("folder_ids") val folderIds: List<Long> = emptyList(),
    @SerializedName("hour") val hour: Int = TeamDigestRules.DEFAULT_BRIEFING_HOUR,
    @SerializedName("timezone") val timezone: String = "UTC",
    @SerializedName("email_teammates") val emailTeammates: Boolean = false,
    @SerializedName("can_edit") val canEdit: Boolean = false,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamBriefingSettings? {
            if (obj == null) return null
            if (!obj.has("enabled") && !obj.has("hour") && !obj.has("timezone")) return null
            return TeamBriefingSettings(
                enabled = obj.digestBool("enabled", false),
                folderIds = obj.digestLongs("folder_ids"),
                hour = obj.digestInt("hour") ?: TeamDigestRules.DEFAULT_BRIEFING_HOUR,
                timezone = obj.digestString("timezone") ?: "UTC",
                emailTeammates = obj.digestBool("email_teammates", false),
                canEdit = obj.digestBool("can_edit", false),
            )
        }

        fun fromBody(body: JsonObject?): TeamBriefingSettings? = fromJson(body?.get("settings") as? JsonObject)
    }
}

data class TeamBriefingStory(
    @SerializedName("story_hash") val storyHash: String = "",
    @SerializedName("feed_id") val feedId: Long = 0L,
    @SerializedName("feed_title") val feedTitle: String = "",
    @SerializedName("title") val title: String = "",
    @SerializedName("permalink") val permalink: String = "",
    @SerializedName("excerpt") val excerpt: String = "",
    @SerializedName("published_at") val publishedAt: Long? = null,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamBriefingStory? {
            if (obj == null) return null
            val title = obj.digestString("title") ?: return null
            return TeamBriefingStory(
                storyHash = obj.digestString("story_hash").orEmpty(),
                feedId = obj.digestLong("feed_id") ?: 0L,
                feedTitle = obj.digestString("feed_title").orEmpty(),
                title = title,
                permalink = obj.digestString("permalink").orEmpty(),
                excerpt = obj.digestString("excerpt").orEmpty(),
                publishedAt = obj.digestLong("published_at"),
            )
        }
    }
}

data class TeamBriefingSection(
    @SerializedName("folder_id") val folderId: Long = 0L,
    @SerializedName("folder_title") val folderTitle: String = "",
    @SerializedName("stories") val stories: List<TeamBriefingStory> = emptyList(),
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamBriefingSection? {
            if (obj == null) return null
            val stories =
                (obj.get("stories") as? JsonArray)
                    ?.mapNotNull { TeamBriefingStory.fromJson(it as? JsonObject) }
                    .orEmpty()
            return TeamBriefingSection(
                folderId = obj.digestLong("folder_id") ?: 0L,
                folderTitle = obj.digestString("folder_title").orEmpty(),
                stories = stories,
            )
        }
    }
}

data class TeamBriefing(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("date") val date: String = "",
    @SerializedName("title") val title: String = "",
    @SerializedName("summary_html") val summaryHtml: String = "",
    @SerializedName("sections") val sections: List<TeamBriefingSection> = emptyList(),
    @SerializedName("story_count") val storyCount: Int = 0,
    @SerializedName("folder_ids") val folderIds: List<Long> = emptyList(),
    @SerializedName("model") val model: String = "",
    @SerializedName("created_at") val createdAt: Long? = null,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamBriefing? {
            if (obj == null) return null
            val id = obj.digestLong("id") ?: return null
            val sections =
                (obj.get("sections") as? JsonArray)
                    ?.mapNotNull { TeamBriefingSection.fromJson(it as? JsonObject) }
                    .orEmpty()
            return TeamBriefing(
                id = id,
                date = obj.digestString("date").orEmpty(),
                title = obj.digestString("title").orEmpty(),
                summaryHtml = obj.digestStringAllowEmpty("summary_html").orEmpty(),
                sections = sections,
                storyCount = obj.digestInt("story_count") ?: 0,
                folderIds = obj.digestLongs("folder_ids"),
                model = obj.digestString("model").orEmpty(),
                createdAt = obj.digestLong("created_at"),
            )
        }

        fun listFrom(body: JsonObject?): List<TeamBriefing> =
            (body?.get("briefings") as? JsonArray)?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamBriefingPayload(
    val settings: TeamBriefingSettings,
    val briefings: List<TeamBriefing>,
    val latest: TeamBriefing?,
) {
    companion object {
        fun from(body: JsonObject?): TeamBriefingPayload? {
            if (body == null) return null
            val settings = TeamBriefingSettings.fromBody(body) ?: return null
            val briefings = TeamBriefing.listFrom(body)
            val latest = TeamBriefing.fromJson(body.get("latest") as? JsonObject) ?: briefings.firstOrNull()
            return TeamBriefingPayload(
                settings = settings,
                briefings = briefings,
                latest = latest,
            )
        }
    }
}

// ===== Weekly Reports =====

data class TeamWeeklyReportBranding(
    @SerializedName("white_label") val whiteLabel: Boolean = false,
    @SerializedName("show_newsblur_branding") val showNewsblurBranding: Boolean = true,
    @SerializedName("accent_color") val accentColor: String = TeamDigestRules.DEFAULT_ACCENT_COLOR,
    @SerializedName("logo_url") val logoUrl: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamWeeklyReportBranding {
            if (obj == null) return TeamWeeklyReportBranding()
            return TeamWeeklyReportBranding(
                whiteLabel = obj.digestBool("white_label", false),
                showNewsblurBranding = obj.digestBool("show_newsblur_branding", true),
                accentColor =
                    TeamDigestRules.normalizeHexColor(obj.digestString("accent_color"))
                        ?: TeamDigestRules.DEFAULT_ACCENT_COLOR,
                logoUrl = obj.digestString("logo_url").orEmpty(),
            )
        }
    }
}

data class TeamWeeklyReportSummary(
    @SerializedName("folders") val folders: Int = 0,
    @SerializedName("feeds") val feeds: Int = 0,
    @SerializedName("teammates") val teammates: Int = 0,
    @SerializedName("stories_received") val storiesReceived: Int = 0,
    @SerializedName("stories_read") val storiesRead: Int = 0,
    @SerializedName("read_pct") val readPct: Double = 0.0,
    @SerializedName("broken_feed_alerts") val brokenFeedAlerts: Int = 0,
    @SerializedName("digests_sent") val digestsSent: Int = 0,
    @SerializedName("digest_opens") val digestOpens: Int = 0,
    @SerializedName("digest_clicks") val digestClicks: Int = 0,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamWeeklyReportSummary {
            if (obj == null) return TeamWeeklyReportSummary()
            return TeamWeeklyReportSummary(
                folders = obj.digestInt("folders") ?: 0,
                feeds = obj.digestInt("feeds") ?: 0,
                teammates = obj.digestInt("teammates") ?: 0,
                storiesReceived = obj.digestInt("stories_received") ?: 0,
                storiesRead = obj.digestInt("stories_read") ?: 0,
                readPct = obj.digestDouble("read_pct") ?: 0.0,
                brokenFeedAlerts = obj.digestInt("broken_feed_alerts") ?: 0,
                digestsSent = obj.digestInt("digests_sent") ?: 0,
                digestOpens = obj.digestInt("digest_opens") ?: 0,
                digestClicks = obj.digestInt("digest_clicks") ?: 0,
            )
        }
    }
}

data class TeamWeeklyReportFolder(
    @SerializedName("folder_id") val folderId: Long = 0L,
    @SerializedName("title") val title: String = "",
    @SerializedName("feed_count") val feedCount: Int = 0,
    @SerializedName("stories_received") val storiesReceived: Int = 0,
    @SerializedName("stories_read") val storiesRead: Int = 0,
    @SerializedName("read_pct") val readPct: Double = 0.0,
    @SerializedName("read_mode") val readMode: String = "shared",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamWeeklyReportFolder? {
            if (obj == null) return null
            val fid = obj.digestLong("folder_id") ?: return null
            return TeamWeeklyReportFolder(
                folderId = fid,
                title = obj.digestString("title").orEmpty(),
                feedCount = obj.digestInt("feed_count") ?: 0,
                storiesReceived = obj.digestInt("stories_received") ?: 0,
                storiesRead = obj.digestInt("stories_read") ?: 0,
                readPct = obj.digestDouble("read_pct") ?: 0.0,
                readMode = obj.digestString("read_mode") ?: "shared",
            )
        }
    }
}

data class TeamWeeklyReportTopFeed(
    @SerializedName("feed_id") val feedId: Long = 0L,
    @SerializedName("title") val title: String = "",
    @SerializedName("stories") val stories: Int = 0,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamWeeklyReportTopFeed? {
            if (obj == null) return null
            val fid = obj.digestLong("feed_id") ?: return null
            return TeamWeeklyReportTopFeed(
                feedId = fid,
                title = obj.digestString("title").orEmpty(),
                stories = obj.digestInt("stories") ?: 0,
            )
        }
    }
}

data class TeamWeeklyReportTeammate(
    @SerializedName("user_id") val userId: Long = 0L,
    @SerializedName("username") val username: String = "",
    @SerializedName("actions") val actions: Int = 0,
    @SerializedName("claims") val claims: Int = 0,
    @SerializedName("comments") val comments: Int = 0,
    @SerializedName("saves") val saves: Int = 0,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamWeeklyReportTeammate? {
            if (obj == null) return null
            val uid = obj.digestLong("user_id") ?: return null
            return TeamWeeklyReportTeammate(
                userId = uid,
                username = obj.digestString("username").orEmpty(),
                actions = obj.digestInt("actions") ?: 0,
                claims = obj.digestInt("claims") ?: 0,
                comments = obj.digestInt("comments") ?: 0,
                saves = obj.digestInt("saves") ?: 0,
            )
        }
    }
}

data class TeamWeeklyReport(
    @SerializedName("team_name") val teamName: String = "",
    @SerializedName("period_start") val periodStart: String = "",
    @SerializedName("period_end") val periodEnd: String = "",
    @SerializedName("days") val days: Int = 7,
    @SerializedName("branding") val branding: TeamWeeklyReportBranding = TeamWeeklyReportBranding(),
    @SerializedName("summary") val summary: TeamWeeklyReportSummary = TeamWeeklyReportSummary(),
    @SerializedName("folders") val folders: List<TeamWeeklyReportFolder> = emptyList(),
    @SerializedName("top_feeds") val topFeeds: List<TeamWeeklyReportTopFeed> = emptyList(),
    @SerializedName("teammates") val teammates: List<TeamWeeklyReportTeammate> = emptyList(),
) {
    companion object {
        fun fromBody(body: JsonObject?): TeamWeeklyReport? {
            val obj = body?.get("report") as? JsonObject ?: return null
            return TeamWeeklyReport(
                teamName = obj.digestString("team_name").orEmpty(),
                periodStart = obj.digestString("period_start").orEmpty(),
                periodEnd = obj.digestString("period_end").orEmpty(),
                days = obj.digestInt("days") ?: 7,
                branding = TeamWeeklyReportBranding.fromJson(obj.get("branding") as? JsonObject),
                summary = TeamWeeklyReportSummary.fromJson(obj.get("summary") as? JsonObject),
                folders =
                    (obj.get("folders") as? JsonArray)
                        ?.mapNotNull { TeamWeeklyReportFolder.fromJson(it as? JsonObject) }
                        .orEmpty(),
                topFeeds =
                    (obj.get("top_feeds") as? JsonArray)
                        ?.mapNotNull { TeamWeeklyReportTopFeed.fromJson(it as? JsonObject) }
                        .orEmpty(),
                teammates =
                    (obj.get("teammates") as? JsonArray)
                        ?.mapNotNull { TeamWeeklyReportTeammate.fromJson(it as? JsonObject) }
                        .orEmpty(),
            )
        }
    }
}

enum class TeamReportExportFormat(
    val wireValue: String,
    val extension: String,
    val mimeType: String,
) {
    PDF("pdf", "pdf", "application/pdf"),
    XLSX("xlsx", "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    CSV("csv", "csv", "text/csv"),
}

// ===== Per-Folder Publishing =====

enum class TeamPublishSurface(
    val wireValue: String,
    @param:StringRes val labelRes: Int,
) {
    PUBLIC_PAGE("public_page", R.string.team_digests_surface_public_page),
    FEED("feed", R.string.team_digests_surface_feed),
    WIDGET("widget", R.string.team_digests_surface_widget),
}

data class TeamFolderPublish(
    @SerializedName("folder_id") val folderId: Long = 0L,
    @SerializedName("folder_title") val folderTitle: String = "",
    @SerializedName("public_page_enabled") val publicPageEnabled: Boolean = false,
    @SerializedName("public_page_url") val publicPageUrl: String? = null,
    @SerializedName("public_page_slug") val publicPageSlug: String = "",
    @SerializedName("public_page_title") val publicPageTitle: String = "",
    @SerializedName("public_page_description") val publicPageDescription: String = "",
    @SerializedName("feed_enabled") val feedEnabled: Boolean = false,
    @SerializedName("rss_url") val rssUrl: String? = null,
    @SerializedName("json_url") val jsonUrl: String? = null,
    @SerializedName("widget_enabled") val widgetEnabled: Boolean = false,
    @SerializedName("widget_url") val widgetUrl: String? = null,
    @SerializedName("widget_theme") val widgetTheme: String = TeamDigestRules.WIDGET_THEME_AUTO,
    @SerializedName("widget_max_stories") val widgetMaxStories: Int = 10,
    @SerializedName("widget_show_summaries") val widgetShowSummaries: Boolean = true,
    @SerializedName("iframe_snippet") val iframeSnippet: String? = null,
    @SerializedName("script_snippet") val scriptSnippet: String? = null,
    @SerializedName("can_edit") val canEdit: Boolean = true,
) {
    fun toDraft(): TeamFolderPublishDraft =
        TeamFolderPublishDraft(
            folderId = folderId,
            publicPageEnabled = publicPageEnabled,
            publicPageSlug = publicPageSlug,
            publicPageTitle = publicPageTitle,
            publicPageDescription = publicPageDescription,
            feedEnabled = feedEnabled,
            widgetEnabled = widgetEnabled,
            widgetTheme = widgetTheme,
            widgetMaxStories = widgetMaxStories,
            widgetShowSummaries = widgetShowSummaries,
        )

    companion object {
        fun fromJson(obj: JsonObject?): TeamFolderPublish? {
            if (obj == null) return null
            val fid = obj.digestLong("folder_id") ?: return null
            return TeamFolderPublish(
                folderId = fid,
                folderTitle = obj.digestString("folder_title").orEmpty(),
                publicPageEnabled = obj.digestBool("public_page_enabled", false),
                publicPageUrl = obj.digestString("public_page_url"),
                publicPageSlug = obj.digestString("public_page_slug").orEmpty(),
                publicPageTitle = obj.digestString("public_page_title").orEmpty(),
                publicPageDescription = obj.digestString("public_page_description").orEmpty(),
                feedEnabled = obj.digestBool("feed_enabled", false),
                rssUrl = obj.digestString("rss_url"),
                jsonUrl = obj.digestString("json_url"),
                widgetEnabled = obj.digestBool("widget_enabled", false),
                widgetUrl = obj.digestString("widget_url"),
                widgetTheme = obj.digestString("widget_theme") ?: TeamDigestRules.WIDGET_THEME_AUTO,
                widgetMaxStories = obj.digestInt("widget_max_stories") ?: 10,
                widgetShowSummaries = obj.digestBool("widget_show_summaries", true),
                iframeSnippet = obj.digestString("iframe_snippet"),
                scriptSnippet = obj.digestString("script_snippet"),
                canEdit = obj.digestBool("can_edit", true),
            )
        }

        fun fromBody(body: JsonObject?): TeamFolderPublish? = fromJson(body?.get("publish") as? JsonObject)

        fun listFrom(body: JsonObject?): List<TeamFolderPublish> =
            (body?.get("publishes") as? JsonArray)?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamFolderPublishDraft(
    val folderId: Long,
    val publicPageEnabled: Boolean = false,
    val publicPageSlug: String = "",
    val publicPageTitle: String = "",
    val publicPageDescription: String = "",
    val feedEnabled: Boolean = false,
    val widgetEnabled: Boolean = false,
    val widgetTheme: String = TeamDigestRules.WIDGET_THEME_AUTO,
    val widgetMaxStories: Int = 10,
    val widgetShowSummaries: Boolean = true,
)

// ===== Rules, Validation & Formatting =====

object TeamDigestRules {
    const val DEFAULT_ACCENT_COLOR = "#3B6B46"
    const val DEFAULT_BRIEFING_HOUR = 7

    const val LAYOUT_MAGAZINE = "magazine"
    const val LAYOUT_COMPACT = "compact"
    const val LAYOUT_EXECUTIVE = "executive"

    const val CADENCE_DAILY = "daily"
    const val CADENCE_WEEKDAYS = "weekdays"
    const val CADENCE_WEEKLY = "weekly"

    const val WIDGET_THEME_AUTO = "auto"
    const val WIDGET_THEME_LIGHT = "light"
    const val WIDGET_THEME_DARK = "dark"

    const val MAX_NAME_LENGTH = 120
    const val MAX_SENDER_NAME_LENGTH = 120
    const val MAX_LOGO_URL_LENGTH = 1024
    const val MAX_INTRO_NOTE_LENGTH = 2000
    const val MAX_RECIPIENTS_PER_DIGEST = 200
    const val MIN_STORIES = 1
    const val MAX_STORIES = 50
    const val MIN_REPORT_DAYS = 1
    const val MAX_REPORT_DAYS = 90
    const val MAX_PUBLIC_TITLE_LENGTH = 120
    const val MAX_PUBLIC_DESC_LENGTH = 500

    val LAYOUTS = listOf(LAYOUT_MAGAZINE, LAYOUT_COMPACT, LAYOUT_EXECUTIVE)
    val CADENCES = listOf(CADENCE_DAILY, CADENCE_WEEKDAYS, CADENCE_WEEKLY)
    val WIDGET_THEMES = listOf(WIDGET_THEME_AUTO, WIDGET_THEME_LIGHT, WIDGET_THEME_DARK)
    val REPORT_DAY_OPTIONS = listOf(7, 14, 30)

    private val HEX_COLOR_PATTERN = Regex("^#[0-9A-Fa-f]{6}$")
    private val SIMPLE_EMAIL_PATTERN = Regex("^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$")
    private val NAMED_RECIPIENT_PATTERN = Regex("^(.*)<([^>]+)>$")
    private val PUBLISH_SLUG_PATTERN = Regex("^[a-z0-9][a-z0-9-]{0,78}[a-z0-9]?$")
    private val DATA_IMAGE_PATTERN = Regex("^data:image/[a-zA-Z0-9.+-]+;base64,[A-Za-z0-9+/=\\s]+$")

    enum class ValidationError(
        @param:StringRes val messageRes: Int,
    ) {
        INVALID_HEX_COLOR(R.string.team_digests_error_invalid_hex),
        INVALID_LOGO_URL(R.string.team_digests_error_invalid_logo),
        ENTERPRISE_ONLY(R.string.team_digests_error_enterprise_only),
        NAME_REQUIRED(R.string.team_digests_error_name_required),
        NAME_TOO_LONG(R.string.team_digests_error_name_too_long),
        INVALID_LAYOUT(R.string.team_digests_error_invalid_layout),
        INVALID_CADENCE(R.string.team_digests_error_invalid_cadence),
        INVALID_SCHEDULE(R.string.team_digests_error_invalid_schedule),
        INVALID_TIMEZONE(R.string.team_digests_error_invalid_timezone),
        INVALID_MAX_STORIES(R.string.team_digests_error_invalid_max_stories),
        INTRO_TOO_LONG(R.string.team_digests_error_intro_too_long),
        INVALID_EMAIL(R.string.team_digests_error_invalid_email),
        TOO_MANY_RECIPIENTS(R.string.team_digests_error_too_many_recipients),
        INVALID_PUBLISH(R.string.team_digests_error_invalid_publish),
    }

    data class ValidationResult(
        val ok: Boolean,
        val error: ValidationError? = null,
    ) {
        companion object {
            val VALID = ValidationResult(true, null)

            fun fail(error: ValidationError) = ValidationResult(false, error)
        }
    }

    data class ParsedRecipient(
        val email: String,
        val name: String = "",
    ) {
        fun formatted(): String = if (name.isNotBlank()) "$name <$email>" else email
    }

    data class RecipientParseResult(
        val recipients: List<ParsedRecipient>,
        val error: ValidationError? = null,
        val invalidToken: String? = null,
    ) {
        val ok: Boolean get() = error == null
    }

    // ---- Branding & White Label ----

    /** True only when the team is on an active Premium Team Enterprise plan (server-enforced). */
    fun canEnableWhiteLabel(branding: TeamBranding?): Boolean = branding?.whiteLabelEligible == true

    fun isValidHexColor(raw: String?): Boolean {
        val trimmed = raw?.trim().orEmpty()
        return HEX_COLOR_PATTERN.matches(trimmed)
    }

    fun normalizeHexColor(raw: String?): String? {
        val trimmed = raw?.trim().orEmpty()
        return if (HEX_COLOR_PATTERN.matches(trimmed)) trimmed.uppercase(Locale.US) else null
    }

    /** Parses a validated #RRGGBB string into an opaque ARGB color int without Android Color dependencies. */
    fun parseHexColorArgb(raw: String?): Int? {
        val hex = normalizeHexColor(raw) ?: return null
        val rgb = hex.substring(1).toIntOrNull(16) ?: return null
        return (0xFF shl 24) or rgb
    }

    fun isValidLogoUrl(raw: String?): Boolean {
        val text = raw?.trim().orEmpty()
        if (text.isEmpty()) return true
        if (text.startsWith("data:image/", ignoreCase = true)) {
            return DATA_IMAGE_PATTERN.matches(text)
        }
        if (text.length > MAX_LOGO_URL_LENGTH) return false
        return try {
            val uri = URI(text)
            uri.scheme?.equals("https", ignoreCase = true) == true && !uri.host.isNullOrBlank()
        } catch (_: Exception) {
            false
        }
    }

    fun validateBrandingDraft(
        draft: TeamBrandingDraft,
        whiteLabelEligible: Boolean,
    ): ValidationResult {
        if (!draft.clearLogo && draft.logoUrl != null && !isValidLogoUrl(draft.logoUrl)) {
            return ValidationResult.fail(ValidationError.INVALID_LOGO_URL)
        }
        val color = draft.accentColor.trim()
        if (color.isNotEmpty() && !isValidHexColor(color)) {
            return ValidationResult.fail(ValidationError.INVALID_HEX_COLOR)
        }
        if (draft.whiteLabel && !whiteLabelEligible) {
            return ValidationResult.fail(ValidationError.ENTERPRISE_ONLY)
        }
        return ValidationResult.VALID
    }

    // ---- Digest Recipients & Validation ----

    /**
     * Parses comma-, semicolon-, or newline-separated recipients in either `alice@example.com` or
     * `Alice Smith <alice@example.com>` form, deduplicating by lowercase email and enforcing the
     * 200-recipient limit (apps/team/digests.py _parse_recipients).
     */
    fun parseRecipients(raw: String): RecipientParseResult {
        val parts = raw.split(Regex("[,;\\n]+")).map { it.trim() }.filter { it.isNotEmpty() }
        val parsed = mutableListOf<ParsedRecipient>()
        val seen = linkedSetOf<String>()
        for (part in parts) {
            val match = NAMED_RECIPIENT_PATTERN.matchEntire(part)
            val name: String
            val email: String
            if (match != null) {
                name = match.groupValues[1].trim().trim('"').replace(Regex("\\s+"), " ").take(MAX_NAME_LENGTH)
                email = match.groupValues[2].trim().lowercase(Locale.US)
            } else {
                name = ""
                email = part.lowercase(Locale.US)
            }
            if (!SIMPLE_EMAIL_PATTERN.matches(email)) {
                return RecipientParseResult(emptyList(), ValidationError.INVALID_EMAIL, part)
            }
            if (seen.add(email)) {
                parsed += ParsedRecipient(email = email, name = name)
            }
        }
        if (parsed.size > MAX_RECIPIENTS_PER_DIGEST) {
            return RecipientParseResult(emptyList(), ValidationError.TOO_MANY_RECIPIENTS)
        }
        return RecipientParseResult(parsed)
    }

    fun formatRecipientsForInput(recipients: List<TeamDigestRecipient>): String =
        recipients.joinToString("\n") { r ->
            if (r.name.isNotBlank()) "${r.name} <${r.email}>" else r.email
        }

    fun effectiveIncludeAiSummary(
        layout: String,
        includeAiSummary: Boolean,
    ): Boolean = includeAiSummary || layout.trim().lowercase(Locale.US) == LAYOUT_EXECUTIVE

    fun validateDigestDraft(draft: TeamDigestDraft): ValidationResult {
        val name = draft.name.trim().replace(Regex("\\s+"), " ")
        if (name.isEmpty()) return ValidationResult.fail(ValidationError.NAME_REQUIRED)
        if (name.length > MAX_NAME_LENGTH) return ValidationResult.fail(ValidationError.NAME_TOO_LONG)

        val layout = draft.layout.trim().lowercase(Locale.US)
        if (layout !in LAYOUTS) return ValidationResult.fail(ValidationError.INVALID_LAYOUT)

        val cadence = draft.cadence.trim().lowercase(Locale.US)
        if (cadence !in CADENCES) return ValidationResult.fail(ValidationError.INVALID_CADENCE)

        if (draft.sendDay !in 0..6 || draft.sendHour !in 0..23) {
            return ValidationResult.fail(ValidationError.INVALID_SCHEDULE)
        }
        if (!TeamAlertRules.isValidTimezone(draft.timezone)) {
            return ValidationResult.fail(ValidationError.INVALID_TIMEZONE)
        }
        if (draft.maxStories !in MIN_STORIES..MAX_STORIES) {
            return ValidationResult.fail(ValidationError.INVALID_MAX_STORIES)
        }
        if (draft.introNote.trim().length > MAX_INTRO_NOTE_LENGTH) {
            return ValidationResult.fail(ValidationError.INTRO_TOO_LONG)
        }
        val parsedRecipients = parseRecipients(draft.recipientsText)
        if (!parsedRecipients.ok) {
            return ValidationResult.fail(parsedRecipients.error ?: ValidationError.INVALID_EMAIL)
        }
        return ValidationResult.VALID
    }

    // ---- Schedule, Layout & Stats Formatting ----

    fun formatHour(hour: Int): String = String.format(Locale.US, "%02d:00", hour.coerceIn(0, 23))

    fun dayShortName(
        dayIndex: Int,
        locale: Locale = Locale.getDefault(),
    ): String {
        val day = TeamScheduleRules.DAYS_OF_WEEK.firstOrNull { it.index == dayIndex } ?: TeamScheduleRules.DAYS_OF_WEEK.first()
        return TeamScheduleRules.shortDayName(day, locale)
    }

    fun scheduleSummary(
        cadence: String,
        sendDay: Int,
        sendHour: Int,
        timezone: String,
    ): String {
        val clock = formatHour(sendHour)
        val tz = timezone.ifBlank { "UTC" }
        return when (cadence.trim().lowercase(Locale.US)) {
            CADENCE_DAILY -> "Daily at $clock ($tz)"
            CADENCE_WEEKDAYS -> "Weekdays at $clock ($tz)"
            else -> "Weekly on ${dayShortName(sendDay)} at $clock ($tz)"
        }
    }

    fun scheduleSummary(digest: TeamDigest): String =
        scheduleSummary(digest.cadence, digest.sendDay, digest.sendHour, digest.timezone)

    @StringRes
    fun layoutLabelRes(layout: String?): Int =
        when (layout?.trim()?.lowercase(Locale.US)) {
            LAYOUT_COMPACT -> R.string.team_digests_layout_compact
            LAYOUT_EXECUTIVE -> R.string.team_digests_layout_executive
            else -> R.string.team_digests_layout_magazine
        }

    @StringRes
    fun layoutDescriptionRes(layout: String?): Int =
        when (layout?.trim()?.lowercase(Locale.US)) {
            LAYOUT_COMPACT -> R.string.team_digests_layout_compact_desc
            LAYOUT_EXECUTIVE -> R.string.team_digests_layout_executive_desc
            else -> R.string.team_digests_layout_magazine_desc
        }

    @StringRes
    fun cadenceLabelRes(cadence: String?): Int =
        when (cadence?.trim()?.lowercase(Locale.US)) {
            CADENCE_DAILY -> R.string.team_digests_cadence_daily
            CADENCE_WEEKDAYS -> R.string.team_digests_cadence_weekdays
            else -> R.string.team_digests_cadence_weekly
        }

    @StringRes
    fun widgetThemeLabelRes(theme: String?): Int =
        when (theme?.trim()?.lowercase(Locale.US)) {
            WIDGET_THEME_LIGHT -> R.string.team_digests_publish_widget_theme_light
            WIDGET_THEME_DARK -> R.string.team_digests_publish_widget_theme_dark
            else -> R.string.team_digests_publish_widget_theme_auto
        }

    /** Formats a percentage (e.g. open rate, click rate, read %) cleanly: 0%, 50%, 62.5%. */
    fun formatRate(rate: Double): String {
        if (rate.isNaN() || rate.isInfinite() || rate <= 0.0) return "0%"
        val clamped = rate.coerceIn(0.0, 100.0)
        val rounded = Math.round(clamped * 10.0) / 10.0
        return if (rounded == rounded.toLong().toDouble()) {
            "${rounded.toLong()}%"
        } else {
            String.format(Locale.US, "%.1f%%", rounded)
        }
    }

    fun formatCountRate(
        unique: Int,
        total: Int,
    ): String {
        if (total <= 0 || unique <= 0) return "0%"
        return formatRate(100.0 * unique.toDouble() / total.toDouble())
    }

    // ---- Briefing Validation & Summary ----

    fun validateBriefingSettings(settings: TeamBriefingSettings): ValidationResult {
        if (settings.hour !in 0..23) return ValidationResult.fail(ValidationError.INVALID_SCHEDULE)
        if (!TeamAlertRules.isValidTimezone(settings.timezone)) {
            return ValidationResult.fail(ValidationError.INVALID_TIMEZONE)
        }
        return ValidationResult.VALID
    }

    fun briefingScheduleSummary(settings: TeamBriefingSettings): String =
        "Daily at ${formatHour(settings.hour)} (${settings.timezone.ifBlank { "UTC" }})"

    // ---- Weekly Report Export URLs & Filenames ----

    fun clampReportDays(days: Int): Int = days.coerceIn(MIN_REPORT_DAYS, MAX_REPORT_DAYS)

    fun weeklyReportExportPath(
        teamId: Long,
        format: TeamReportExportFormat,
        days: Int = 7,
    ): String = "/team/reports/weekly/export?team_id=$teamId&format=${format.wireValue}&days=${clampReportDays(days)}"

    fun weeklyReportExportUrl(
        baseUrl: String,
        teamId: Long,
        format: TeamReportExportFormat,
        days: Int = 7,
    ): String = baseUrl.trimEnd('/') + weeklyReportExportPath(teamId, format, days)

    fun weeklyReportFilename(
        teamName: String,
        periodEnd: String,
        format: TeamReportExportFormat,
    ): String {
        val slug =
            teamName
                .lowercase(Locale.US)
                .replace(Regex("[^a-z0-9_-]+"), "-")
                .trim('-')
                .ifEmpty { "team" }
        val dateTag = periodEnd.trim().ifEmpty { "weekly" }
        return "$slug-report-$dateTag.${format.extension}"
    }

    // ---- Folder Publishing Validation & Snippets ----

    fun isValidPublishSlug(slug: String): Boolean {
        val trimmed = slug.trim().lowercase(Locale.US)
        return trimmed.isEmpty() || PUBLISH_SLUG_PATTERN.matches(trimmed)
    }

    fun validateFolderPublish(draft: TeamFolderPublishDraft): ValidationResult {
        val theme = draft.widgetTheme.trim().lowercase(Locale.US)
        if (theme !in WIDGET_THEMES) return ValidationResult.fail(ValidationError.INVALID_PUBLISH)
        if (draft.widgetMaxStories !in MIN_STORIES..MAX_STORIES) {
            return ValidationResult.fail(ValidationError.INVALID_PUBLISH)
        }
        if (draft.publicPageTitle.trim().length > MAX_PUBLIC_TITLE_LENGTH) {
            return ValidationResult.fail(ValidationError.INVALID_PUBLISH)
        }
        if (draft.publicPageDescription.trim().length > MAX_PUBLIC_DESC_LENGTH) {
            return ValidationResult.fail(ValidationError.INVALID_PUBLISH)
        }
        if (!isValidPublishSlug(draft.publicPageSlug)) {
            return ValidationResult.fail(ValidationError.INVALID_PUBLISH)
        }
        return ValidationResult.VALID
    }

    fun activeSurfaceCount(publish: TeamFolderPublish): Int =
        (if (publish.publicPageEnabled) 1 else 0) +
            (if (publish.feedEnabled) 1 else 0) +
            (if (publish.widgetEnabled) 1 else 0)

    fun iframeSnippet(publish: TeamFolderPublish): String? {
        if (!publish.widgetEnabled) return null
        publish.iframeSnippet?.takeIf { it.isNotBlank() }?.let { return it }
        val url = publish.widgetUrl?.takeIf { it.isNotBlank() } ?: return null
        return """<iframe src="$url" style="width:100%;min-height:480px;border:0;" loading="lazy"></iframe>"""
    }

    fun scriptSnippet(publish: TeamFolderPublish): String? {
        if (!publish.widgetEnabled) return null
        publish.scriptSnippet?.takeIf { it.isNotBlank() }?.let { return it }
        val url = publish.widgetUrl?.takeIf { it.isNotBlank() } ?: return null
        return """<script async src="${url.trimEnd('/')}/embed.js"></script>"""
    }
}

// ===== Request Builders =====

object TeamDigestRequests {
    private fun base(teamId: Long) = listOf("team_id" to teamId.toString())

    // ---- Branding ----

    fun getBranding(teamId: Long) = Request("/team/branding", base(teamId), post = false)

    fun saveBranding(
        teamId: Long,
        draft: TeamBrandingDraft,
        whiteLabelEligible: Boolean,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        if (draft.clearLogo) {
            params += "clear_logo" to "1"
        } else if (draft.logoUrl != null) {
            params += "logo_url" to draft.logoUrl.trim()
        }
        val color = draft.accentColor.trim()
        params += "accent_color" to (TeamDigestRules.normalizeHexColor(color) ?: color)
        params += "sender_name" to draft.senderName.trim().take(TeamDigestRules.MAX_SENDER_NAME_LENGTH)
        if (whiteLabelEligible) {
            params += "white_label" to if (draft.whiteLabel) "1" else "0"
        } else if (!draft.whiteLabel) {
            params += "white_label" to "0"
        }
        return Request("/team/branding", params, post = true)
    }

    // ---- Scheduled Email Digests ----

    fun listDigests(teamId: Long) = Request("/team/digests", base(teamId), post = false)

    fun saveDigest(
        teamId: Long,
        draft: TeamDigestDraft,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        draft.digestId?.let { params += "digest_id" to it.toString() }
        val layout = draft.layout.trim().lowercase(Locale.US)
        val includeAi = TeamDigestRules.effectiveIncludeAiSummary(layout, draft.includeAiSummary)
        params += "name" to draft.name.trim()
        params += "folder_id" to (draft.folderId?.toString() ?: "")
        params += "layout" to layout
        params += "cadence" to draft.cadence.trim().lowercase(Locale.US)
        params += "send_day" to draft.sendDay.toString()
        params += "send_hour" to draft.sendHour.toString()
        params += "timezone" to draft.timezone.trim().ifEmpty { "UTC" }
        params += "max_stories" to draft.maxStories.toString()
        params += "intro_note" to draft.introNote.trim()
        params += "include_ai_summary" to if (includeAi) "1" else "0"
        params += "track_opens_clicks" to if (draft.trackOpensClicks) "1" else "0"
        params += "enabled" to if (draft.enabled) "1" else "0"
        params += "recipients" to draft.recipientsText.trim()
        return Request("/team/digests/save", params, post = true, retry = draft.digestId != null)
    }

    fun deleteDigest(
        teamId: Long,
        digestId: Long,
    ) = Request("/team/digests/delete", base(teamId) + ("digest_id" to digestId.toString()), post = true)

    fun previewDigest(
        teamId: Long,
        digestId: Long,
    ) = Request("/team/digests/preview", base(teamId) + ("digest_id" to digestId.toString()), post = true)

    fun previewDigestDraft(
        teamId: Long,
        draft: TeamDigestDraft,
    ): Request {
        val layout = draft.layout.trim().lowercase(Locale.US)
        val includeAi = TeamDigestRules.effectiveIncludeAiSummary(layout, draft.includeAiSummary)
        val params =
            base(teamId) +
                listOf(
                    "name" to draft.name.trim(),
                    "folder_id" to (draft.folderId?.toString() ?: ""),
                    "layout" to layout,
                    "cadence" to draft.cadence.trim().lowercase(Locale.US),
                    "max_stories" to draft.maxStories.coerceIn(TeamDigestRules.MIN_STORIES, TeamDigestRules.MAX_STORIES).toString(),
                    "intro_note" to draft.introNote.trim(),
                    "include_ai_summary" to if (includeAi) "1" else "0",
                )
        return Request("/team/digests/preview", params, post = true)
    }

    fun sendDigest(
        teamId: Long,
        digestId: Long,
    ) = Request(
        "/team/digests/send",
        base(teamId) + ("digest_id" to digestId.toString()),
        post = true,
        retry = false,
    )

    fun digestStats(
        teamId: Long,
        digestId: Long,
    ) = Request("/team/digests/stats", base(teamId) + ("digest_id" to digestId.toString()), post = false)

    // ---- AI Daily Team Briefing ----

    fun getBriefing(teamId: Long) = Request("/team/briefing", base(teamId), post = false)

    fun saveBriefingSettings(
        teamId: Long,
        settings: TeamBriefingSettings,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        params += "enabled" to if (settings.enabled) "1" else "0"
        settings.folderIds.distinct().sorted().forEach { fid ->
            params += "folder_ids[]" to fid.toString()
        }
        params += "hour" to settings.hour.toString()
        params += "timezone" to settings.timezone.trim().ifEmpty { "UTC" }
        params += "email_teammates" to if (settings.emailTeammates) "1" else "0"
        return Request("/team/briefing/settings", params, post = true)
    }

    fun generateBriefing(
        teamId: Long,
        sendEmail: Boolean? = null,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        sendEmail?.let { params += "send_email" to if (it) "1" else "0" }
        return Request("/team/briefing/generate", params, post = true, retry = false)
    }

    // ---- Weekly Reports ----

    fun getWeeklyReport(
        teamId: Long,
        days: Int = 7,
    ) = Request(
        "/team/reports/weekly",
        base(teamId) + ("days" to TeamDigestRules.clampReportDays(days).toString()),
        post = false,
    )

    // ---- Per-Folder Publishing ----

    fun listFolderPublishes(teamId: Long) = Request("/team/folders/publish", base(teamId), post = false)

    fun getFolderPublish(
        teamId: Long,
        folderId: Long,
    ) = Request("/team/folders/publish", base(teamId) + ("folder_id" to folderId.toString()), post = false)

    fun saveFolderPublish(
        teamId: Long,
        draft: TeamFolderPublishDraft,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        params += "folder_id" to draft.folderId.toString()
        params += "public_page_enabled" to if (draft.publicPageEnabled) "1" else "0"
        params += "public_page_title" to draft.publicPageTitle.trim()
        params += "public_page_description" to draft.publicPageDescription.trim()
        if (draft.publicPageSlug.isNotBlank()) {
            params += "public_page_slug" to draft.publicPageSlug.trim().lowercase(Locale.US)
        }
        params += "feed_enabled" to if (draft.feedEnabled) "1" else "0"
        params += "widget_enabled" to if (draft.widgetEnabled) "1" else "0"
        params += "widget_theme" to draft.widgetTheme.trim().lowercase(Locale.US)
        params += "widget_max_stories" to draft.widgetMaxStories.toString()
        params += "widget_show_summaries" to if (draft.widgetShowSummaries) "1" else "0"
        return Request("/team/folders/publish", params, post = true)
    }

    fun rotateFolderPublish(
        teamId: Long,
        folderId: Long,
        surface: TeamPublishSurface,
    ) = Request(
        "/team/folders/publish/rotate",
        base(teamId) +
            listOf(
                "folder_id" to folderId.toString(),
                "surface" to surface.wireValue,
            ),
        post = true,
        retry = false,
    )
}

// ===== Internal JSON Helpers =====

internal fun JsonObject.digestString(key: String): String? =
    get(key)?.takeIf { it.isJsonPrimitive && (it.asJsonPrimitive.isString || it.asJsonPrimitive.isNumber) }?.asString?.takeIf { it.isNotEmpty() }

internal fun JsonObject.digestStringAllowEmpty(key: String): String? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString

internal fun JsonObject.digestLong(key: String): Long? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong

internal fun JsonObject.digestInt(key: String): Int? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asInt

internal fun JsonObject.digestDouble(key: String): Double? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asDouble

internal fun JsonObject.digestBool(
    key: String,
    default: Boolean,
): Boolean = get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean ?: default

internal fun JsonObject.digestLongs(key: String): List<Long> =
    (get(key) as? JsonArray)?.mapNotNull { el: JsonElement -> el.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong }.orEmpty()
