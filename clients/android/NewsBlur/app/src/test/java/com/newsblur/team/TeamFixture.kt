package com.newsblur.team

import com.google.gson.Gson
import com.newsblur.network.domain.FeedFolderResponse

// TeamFixture.kt: a feed list answer shaped as apps/reader/views.py sends it for maya (23), the owner of Harbor
// Dispatch, with a shared folder (City Hall), a read receipts folder for three people (Competitors) and a personal
// folder (Schools). MakeUseOf (84) is in City Hall and Schools, and maya also keeps it in her own Reading folder.
// Slate (9) is a read receipts site devon muted for the team, also placed at the top of maya's own list.
object TeamFixture {
    const val MAYA = 23L
    const val DEVON = 24L
    const val PRIYA = 25L
    const val JORDAN = 26L
    const val NOOR = 27L

    fun feedList(
        teamFolders: String = TEAM_FOLDERS,
        siteModes: String? = SITE_MODES,
        rootTitle: String = "Harbor Dispatch",
    ): String =
        """
        {
          "authenticated": true,
          "folders": [9, {"Reading": [373, 84]}, {"$rootTitle": [{"City Hall": [84, 113]}, {"Competitors": [295, 9]}, {"Schools": [103, 84]}]}],
          "feeds": {
            "9": {"id": 9, "feed_title": "Slate", "active": false, "team_muted_by": {"user_id": 24, "username": "devon", "date": "2026-11-30"}},
            "373": {"id": 373, "feed_title": "Own", "active": true}
          },
          "team_folders": ${teamFolders.replace("Harbor Dispatch", rootTitle).replace("\"team_name\": \"$rootTitle\"", "\"team_name\": \"Harbor Dispatch\"")},
          "team_sites": {"84": "shared", "113": "shared", "295": "receipts", "9": "receipts"},
          ${if (siteModes != null) "\"team_site_modes\": $siteModes," else ""}
          "team_site_readers": {"84": [23, 24, 25, 26, 27], "113": [23, 24, 25, 26, 27]},
          "team_site_receivers": {"295": [23, 24, 26], "9": [23, 24, 26]}
        }
        """.trimIndent()

    const val MEMBERS =
        """[{"user_id": 23, "username": "maya", "photo_url": null}, {"user_id": 24, "username": "devon", "photo_url": null},
        {"user_id": 25, "username": "priya", "photo_url": null}, {"user_id": 26, "username": "jordan", "photo_url": null},
        {"user_id": 27, "username": "noor", "photo_url": null}]"""

    const val TEAM_FOLDERS =
        """{
          "Harbor Dispatch": {"id": 1, "path": ["Harbor Dispatch"], "read_mode": "shared", "audience": "everyone", "assignees": [],
            "can_edit": true, "root": true, "team_id": 1, "team_name": "Harbor Dispatch", "role": "owner", "members": $MEMBERS},
          "Harbor Dispatch - City Hall": {"id": 2, "path": ["Harbor Dispatch", "City Hall"], "read_mode": "shared",
            "audience": "everyone", "assignees": [23, 24], "can_edit": true},
          "Harbor Dispatch - Competitors": {"id": 8, "path": ["Harbor Dispatch", "Competitors"], "read_mode": "receipts",
            "audience": [23, 24, 26], "assignees": [24], "can_edit": true},
          "Harbor Dispatch - Schools": {"id": 7, "path": ["Harbor Dispatch", "Schools"], "read_mode": "personal",
            "audience": "everyone", "assignees": [27, 99], "can_edit": true}
        }"""

    const val SITE_MODES = """{"9": "receipts", "84": "shared", "103": "personal", "113": "shared", "295": "receipts"}"""

    fun response(json: String = feedList()): FeedFolderResponse = FeedFolderResponse(json, Gson())

    fun team(json: String = feedList()): TeamState = requireNotNull(response(json).teamState)
}
