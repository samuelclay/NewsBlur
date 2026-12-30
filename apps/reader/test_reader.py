import datetime
from unittest.mock import MagicMock, patch
from uuid import uuid4

import redis
from django.conf import settings
from django.contrib.auth.models import AnonymousUser, User
from django.http import Http404
from django.test import RequestFactory, SimpleTestCase, TestCase, TransactionTestCase
from django.test.client import Client
from django.urls import resolve, reverse

from apps.profile.models import Profile
from apps.reader.models import RUserStory, RUserUnreadStory, UserSubscription, UserSubscriptionFolders
from apps.rss_feeds.models import Feed, MStory
from apps.social.models import MSharedStory, MSocialProfile, MSocialSubscription
from utils import json_functions as json


class Test_Reader(TestCase):
    fixtures = [
        "apps/rss_feeds/fixtures/initial_data.json",
        "apps/rss_feeds/fixtures/rss_feeds.json",
        "subscriptions.json",  #'stories.json',
        "apps/rss_feeds/fixtures/gawker1.json",
    ]

    def setUp(self):
        # MongoDB connection is handled by the test runner
        import redis

        # Clear Redis keys for test feeds (using db=10 for tests)
        redis_story_port = (
            settings.REDIS_STORY_PORT
            if hasattr(settings, "REDIS_STORY_PORT")
            else settings.REDIS_STORY.get("port", 6579)
        )
        redis_pool = redis.ConnectionPool(host=settings.REDIS_STORY["host"], port=redis_story_port, db=10)
        r = redis.Redis(connection_pool=redis_pool)
        # Clear read stories for user 3 (conesus) and test feed IDs: 1-10, 766
        test_feed_ids = list(range(1, 11)) + [766]
        r.delete("RS:3")
        r.delete("lRS:3")
        for feed_id in test_feed_ids:
            r.delete(f"RS:3:{feed_id}")
            r.delete(f"zF:{feed_id}")
            r.delete(f"F:{feed_id}")

        self.client = Client()

    def tearDown(self):
        # Database cleanup is handled by the test runner
        pass

    def test_welcome_keeps_reader_skeleton_out_of_crawled_text(self):
        # test_reader.py: templates/reader/welcome.xhtml carries the reader skeleton for Try out
        # NewsBlur. Rendered straight into the page it put the feed list's loading and error states
        # ahead of the hero, and a site audit read the homepage as broken. It has to stay inside a
        # template element, which a crawler reading the raw HTML skips.
        response = Client().get(reverse("index"), HTTP_HOST="testserver")
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")

        template_start = html.index('<template id="NB-welcome-feeds-skeleton">')
        template_end = html.index("</template>", template_start)
        skeleton = html[template_start:template_end]
        page = html[:template_start] + html[template_end:]

        self.assertIn("NB-feeds-list-error", skeleton)
        self.assertNotIn("NB-feeds-list-error", page)
        self.assertLess(template_end, html.index("NB-welcome-header-heading"))

    def test_welcome_whats_new_strips_nested_blog_links_and_uses_tracked_styles(self):
        # test_reader.py: Feature rows in production end with an embedded <a href="...">Read the blog post</a>.
        # Wrapping that raw HTML in an outer <a> breaks layout with a nested anchor; extract the post URL
        # onto the row anchor and strip the trailing link. Also guard against gitignored prototypes/ image URLs.
        from apps.reader.models import Feature

        post_url = "https://blog.newsblur.com/2026/12/15/customize-your-keyboard-shortcuts/"
        Feature.objects.create(
            description=(
                'Works with <a href="https://github.com/samuelclay/NewsBlur">the CLI</a>. '
                "Every keyboard shortcut on the web can now be customized. "
                f'<a href="{post_url}">Read the blog post</a>.'
            )
        )

        response = Client().get(reverse("index"), HTTP_HOST="testserver")
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")

        spine_start = html.index("NB-wvb-sl-spine")
        spine_end = html.index("</ul>", spine_start)
        spine_html = html[spine_start:spine_end]
        first_li_start = spine_html.index("<li ")
        first_li_end = spine_html.index("</li>", first_li_start)
        first_li = spine_html[first_li_start:first_li_end]

        self.assertIn(f'href="{post_url}"', first_li)
        self.assertNotIn("github.com", first_li)
        self.assertEqual(first_li.count("<a "), 1)
        self.assertIn(
            "Works with the CLI. Every keyboard shortcut on the web can now be customized.", first_li
        )
        self.assertNotIn("Read the blog post", first_li)
        self.assertNotIn("prototypes/styles/", html)
        self.assertIn("img/welcome/styles/titles-standard-light.webp", html)

    def test_api_feeds(self):
        self.client.login(username="conesus", password="test")

        response = self.client.get(reverse("load-feeds"))
        content = json.decode(response.content)
        self.assertEqual(len(content["feeds"]), 10)
        self.assertEqual(content["feeds"]["1"]["feed_title"], "The NewsBlur Blog")
        self.assertEqual(
            content["folders"], [{"Tech": [1, 4, 5, {"Deep Tech": [6, 7]}]}, 2, 3, 8, 9, {"Blogs": [8, 9]}, 1]
        )

    def test_unread_counts_ignore_ids_that_are_not_feeds(self):
        """Clients send the name of the open view ("add-site") or a missing id ("None") as a feed
        id. Those match no feed: they must not fail the request, hide the feeds asked for
        alongside them, or turn into a recount of every subscription."""
        self.client.login(username="conesus", password="test")
        UserSubscription.objects.filter(user__username="conesus").update(active=True)

        for url_name, send in (("refresh-feeds", self.client.post), ("feed-unread-count", self.client.get)):
            for not_a_feed in ("add-site", "None"):
                with self.subTest(url_name=url_name, not_a_feed=not_a_feed):
                    alone = json.decode(send(reverse(url_name), {"feed_id": not_a_feed}).content)
                    self.assertEqual(alone["feeds"], {})
                    mixed = json.decode(send(reverse(url_name), {"feed_id": ["1", not_a_feed]}).content)
                    self.assertEqual(list(mixed["feeds"]), ["1"])

        # Naming no feed at all, or a river, still refreshes every subscription.
        for everything in ({}, {"feed_id": "river:Tech"}):
            refreshed = json.decode(self.client.post(reverse("refresh-feeds"), everything).content)
            self.assertGreater(len(refreshed["feeds"]), 1)

    def test_delete_feed(self):
        self.client.login(username="conesus", password="test")
        response = self.client.get(reverse("load-feeds"))
        feeds = json.decode(response.content)
        self.assertEqual(
            feeds["folders"], [{"Tech": [1, 4, 5, {"Deep Tech": [6, 7]}]}, 2, 3, 8, 9, {"Blogs": [8, 9]}, 1]
        )

        # Delete feed
        response = self.client.post(reverse("delete-feed"), {"feed_id": 1, "in_folder": ""})
        response = json.decode(response.content)
        self.assertEqual(response["code"], 1)

        response = self.client.get(reverse("load-feeds"))
        feeds = json.decode(response.content)
        self.assertEqual(
            feeds["folders"], [2, 3, 8, 9, {"Tech": [1, 4, 5, {"Deep Tech": [6, 7]}]}, {"Blogs": [8, 9]}]
        )

        # Delete feed
        response = self.client.post(reverse("delete-feed"), {"feed_id": 9, "in_folder": "Blogs"})
        response = json.decode(response.content)
        self.assertEqual(response["code"], 1)

        response = self.client.get(reverse("load-feeds"))
        feeds = json.decode(response.content)
        self.assertEqual(
            feeds["folders"], [2, 3, 8, 9, {"Tech": [1, 4, 5, {"Deep Tech": [6, 7]}]}, {"Blogs": [8]}]
        )

        # Delete feed
        response = self.client.post(reverse("delete-feed"), {"feed_id": 5, "in_folder": "Tech"})
        response = json.decode(response.content)
        self.assertEqual(response["code"], 1)

        response = self.client.get(reverse("load-feeds"))
        feeds = json.decode(response.content)
        self.assertEqual(
            feeds["folders"], [2, 3, 8, 9, {"Tech": [1, 4, {"Deep Tech": [6, 7]}]}, {"Blogs": [8]}]
        )

        # Delete feed
        response = self.client.post(reverse("delete-feed"), {"feed_id": 4, "in_folder": "Tech"})
        response = json.decode(response.content)
        self.assertEqual(response["code"], 1)

        response = self.client.get(reverse("load-feeds"))
        feeds = json.decode(response.content)
        self.assertEqual(feeds["folders"], [2, 3, 8, 9, {"Tech": [1, {"Deep Tech": [6, 7]}]}, {"Blogs": [8]}])

        # Delete feed
        response = self.client.post(reverse("delete-feed"), {"feed_id": 8, "in_folder": ""})
        response = json.decode(response.content)
        self.assertEqual(response["code"], 1)

        response = self.client.get(reverse("load-feeds"))
        feeds = json.decode(response.content)
        self.assertEqual(feeds["folders"], [2, 3, 9, {"Tech": [1, {"Deep Tech": [6, 7]}]}, {"Blogs": [8]}])

    def test_delete_feed__multiple_folders(self):
        self.client.login(username="conesus", password="test")

        response = self.client.get(reverse("load-feeds"))
        feeds = json.decode(response.content)
        self.assertEqual(
            feeds["folders"], [{"Tech": [1, 4, 5, {"Deep Tech": [6, 7]}]}, 2, 3, 8, 9, {"Blogs": [8, 9]}, 1]
        )

        # Delete feed
        response = self.client.post(reverse("delete-feed"), {"feed_id": 1})
        response = json.decode(response.content)
        self.assertEqual(response["code"], 1)

        response = self.client.get(reverse("load-feeds"))
        feeds = json.decode(response.content)
        self.assertEqual(
            feeds["folders"], [2, 3, 8, 9, {"Tech": [1, 4, 5, {"Deep Tech": [6, 7]}]}, {"Blogs": [8, 9]}]
        )

    def test_move_feeds_by_folder(self):
        self.client.login(username="Dejal", password="test")

        response = self.client.get(reverse("load-feeds"))
        feeds = json.decode(response.content)
        self.assertEqual(
            feeds["folders"],
            [
                5299728,
                644144,
                1187026,
                {"Brainiacs & Opinion": [569, 38, 3581, 183139, 1186180, 15]},
                {
                    "Science & Technology": [
                        731503,
                        140145,
                        1272495,
                        76,
                        161,
                        39,
                        {"Hacker": [5985150, 3323431]},
                    ]
                },
                {"Humor": [212379, 3530, 5994357]},
                {"Videos": [3240, 5168]},
            ],
        )

        # Move feeds by folder
        response = self.client.post(
            reverse("move-feeds-by-folder-to-folder"),
            {
                "feeds_by_folder": '[\n  [\n    "5994357",\n    "Humor"\n  ],\n  [\n    "3530",\n    "Humor"\n  ]\n]',
                "to_folder": "Brainiacs & Opinion",
            },
        )
        response = json.decode(response.content)
        self.assertEqual(response["code"], 1)

        response = self.client.get(reverse("load-feeds"))
        feeds = json.decode(response.content)
        self.assertEqual(
            feeds["folders"],
            [
                5299728,
                644144,
                1187026,
                {"Brainiacs & Opinion": [569, 38, 3581, 183139, 1186180, 15, 5994357, 3530]},
                {
                    "Science & Technology": [
                        731503,
                        140145,
                        1272495,
                        76,
                        161,
                        39,
                        {"Hacker": [5985150, 3323431]},
                    ]
                },
                {"Humor": [212379]},
                {"Videos": [3240, 5168]},
            ],
        )

    def test_load_single_feed(self):
        # from django.conf import settings
        # from django.db import connection
        # settings.DEBUG = True
        # connection.queries = []

        self.client.login(username="conesus", password="test")
        url = reverse("load-single-feed", kwargs=dict(feed_id=1))
        response = self.client.get(url)
        feed = json.decode(response.content)
        self.assertEqual(len(feed["feed_tags"]), 0)
        self.assertEqual(len(feed["classifiers"]["tags"]), 0)
        # self.assert_(connection.queries)

        # settings.DEBUG = False

    def test_load_single_feed_dashboard_skips_feed_opens_and_analytics(self):
        # test_reader.py: reconnect catch-up sends dashboard=true so background refreshes
        # do not inflate feed_opens, trigger unread recalcs, or log page_load analytics.
        from unittest.mock import patch

        self.client.login(username="conesus", password="test")
        user = User.objects.get(username="conesus")
        usersub, _ = UserSubscription.objects.get_or_create(user=user, feed_id=1)
        usersub.feed_opens = 3
        usersub.needs_unread_recalc = False
        usersub.save(update_fields=["feed_opens", "needs_unread_recalc"])

        url = reverse("load-single-feed", kwargs=dict(feed_id=1))
        with patch("apps.reader.views.MAnalyticsLoader.add") as mock_loader_add, patch(
            "apps.reader.views.RStats.add"
        ) as mock_rstats_add:
            response = self.client.get(url, {"dashboard": "true"})
            self.assertEqual(response.status_code, 200)
            usersub.refresh_from_db()
            self.assertEqual(usersub.feed_opens, 3)
            self.assertFalse(usersub.needs_unread_recalc)
            mock_loader_add.assert_not_called()
            mock_rstats_add.assert_not_called()

            # A normal user-initiated load still counts as a feed open and logs page_load.
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            usersub.refresh_from_db()
            self.assertEqual(usersub.feed_opens, 4)
            self.assertTrue(usersub.needs_unread_recalc)
            mock_loader_add.assert_called_once()

    def test_compact_user_subscription_folders(self):
        user = User.objects.all()[0]
        usf, _ = UserSubscriptionFolders.objects.get_or_create(user=user)
        usf.folders = '[2, 3, {"Bloglets": [423, 424, 425]}, {"Blogs": [426, 427, 428, 429, 430, 431, 432, 433, 434, 435, 436, 437, 438, 439, 440, 441, 442, 443, 444, 445, 446, 447, 448, 449, 450, 451, 452, 453, 454, 455, 456, 457, 458, 459, 460, 461, 462, 463, 464, 465, 466, {"People": [471, 472, 473, 474, 475, 476, 477, 478, 479, 480, 481, 482, 483, 484, 485, 486, 487, 488, 489, 490, 491, 492, 493, 494, 495, 496, 497, 498, 499, 500, 501, 502, 503, 504, 505, 506, 507, 508, 509, 510, 511, 512, 513, 514, 515, 516, 517, 518, 519, 520, 521, 522, 523, 524, 525, 526, 527, 528, 867, 946, 947, 948]}, {"Tumblrs": [529, 530, 531, 532, 533, 534, 535, 536, 537, 538, 539, 540, 541, 542, 543, 544, 545, 546, 547, 548, 549]}, {"Photo Blogs": [550, 551, 552, 553, 554, 555, 556]}, {"Travel": [557, 558, 559]}, {"People": [471, 472, 473, 474, 475, 476, 477, 478, 479, 480, 481, 482, 483, 484, 485, 486, 487, 488, 489, 490, 491, 492, 493, 494, 495, 496, 497, 498, 499, 500, 501, 502, 503, 504, 505, 506, 508, 509, 510, 511, 512, 513, 514, 515, 516, 517, 518, 519, 522, 523, 524, 525, 526, 527, 528, 507, 520, 867]}, {"Tumblrs": [529, 530, 531, 532, 533, 534, 535, 536, 537, 538, 539, 540, 541, 542, 543, 544, 545, 546, 547, 548, 549]}, {"Photo Blogs": [550, 551, 552, 553, 554, 555, 556]}, {"Travel": [558, 559, 557]}, 943, {"Link Blogs": [467, 468, 469, 470]}, {"People": [471, 472, 473, 474, 475, 476, 477, 478, 479, 480, 481, 482, 483, 484, 485, 486, 487, 488, 490, 491, 492, 493, 494, 495, 496, 497, 498, 499, 500, 501, 502, 504, 505, 506, 508, 509, 510, 511, 512, 513, 514, 515, 516, 517, 518, 519, 522, 523, 525, 526, 527, 528]}, {"Tumblrs": [529, 530, 531, 532, 533, 534, 535, 536, 537, 538, 539, 540, 541, 542, 543, 544, 545, 546, 547, 548, 549]}, {"Photo Blogs": [550, 551, 552, 553, 554, 555, 556]}, {"Travel": [558, 559]}]}, {"Code": [560, 561, 562, 563, 564, 565, 566, 567, 568, 569, 570, 571, 572, 573, 574, 575, 576, 577, 578, 579, 580, 581, 582, 583]}, {"Cooking": [584, 585, 586, 587, 588, 589, 590, 591, 592, 593, 594, 595, 596, 597, 873, 953]}, {"Meta": [598, 599, 600, 601, 602, 603, 604, 605, 606, 607, 608]}, {"New York": [609, 610, 611, 612, 613, 614]}, {"San Francisco": [615, 616, 617, 618, 619, 620, 621, 622, 623, 624, 625, 626, 627, 628, 629, 630, 631, 632, 633, 634, 875]}, {"Tech": [635, 636, 637, 638, 639, 640, 641, 642, 643, 644, 645, 646, 647, 648, 649, 650, 651, 652, 653, 654, 655, 656, 657, 658, 659, 660, 184, 661, 662, 663, 664, 665, 666]}, {"Comics & Cartoons": [667, 668, 669, 670, 671, 672, 673, 63, 674, 675, 676, 677, 678, 679, 680, 681, 682, 109, 683, 684, 685, 958]}, {"Hardware": [686, 687, 688, 689, 690, 691, 692]}, {"Wood": []}, {"Newsletters": [693, 694, 695, 696, 697, 698, 699, 700, 701, 702, 703, 704, 705, 706, 707, 708, 709, 710, 711, 712, 713, 714, 715, 716, 717, 724, 719, 720, 721, 722, 723, 725, 727, 728, 729, 730, 731, 732, 733, 734, 735, 736, 737, 738, 739, 740, 741, 742, 743, 744, 745, 746, 747, 748, 749, 750, 751, 752, 753, 754, 755, 756, 757, 758, 759, 760, 761, 762, 763, 764, 765, 766, 767, 768, 769, 770, 771, 772, 773, 774, 775, 776, 777, 778, 779, 780, 781, 782, 783, 895]}, {"Woodworking": [784, 785, 786, 787, 788, 789, 790, 791, 792, 793]}, {"Twitter": [794, 795, 796, 797, 798, 799, 800, 801, 802, 803, 804, 805, 806, 807, 838, 915]}, {"News": [808, 809, 810, 811, 812, 813, 814, 815, 816, 817]}, {"Home": [818, 819, 820, 821, 822, 823]}, {"Facebook": [824, 825, 826]}, {"Art": [827, 828]}, {"Science": [403, 404, 405, 401, 402]}, {"Boston": [829, 830]}, {"mobility": [831, 832, 833, 834, 835, 836, 837, 963]}, {"Biking": []}, {"A Muted Folder": [1]}, 1, {"Any Broken Feeds": [916]}, {"Any Broken Feeds, Although Some of These Work Fine": [4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 840, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 841, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 842, 50, 51, 52, 53, 54, 843, 56, 57, 58, 59, 60, 61, 62, 63, 844, 917, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125, 126, 127, 128, 918, 130, 131, 132, 846, 134, 135, 136, 919, 138, 139, 140, 141, 142, 143, 144, 145, 847, 147, 848, 149, 150, 151, 152, 153, 154, 849, 156, 157, 158, 936, 160, 850, 162, 163, 164, 165, 166, 167, 168, 169, 170, 171, 172, 173, 174, 175, 176, 177, 178, 179, 180, 181, 182, 183, 184, 1, 185, 186, 187, 188, 189, 851, 191, 192, 193, 194, 195, 196, 197, 198, 199, 200, 201, 852, 203, 204, 205, 206, 207, 208, 209, 210, 211, 212, 213, 214, 215, 216, 217, 218, 219, 220, 221, 222, 223, 224, 225, 226, 227, 228, 229, 230, 231, 232, 233, 234, 235, 236, 237, 238, 239, 240, 241, 853, 243, 854, 245, 246, 247, 248, 249, 250, 251, 252, 253, 254, 255, 256, 257, 258, 259, 260, 261, 262, 263, 264, 265, 266, 267, 856, 269, 270, 271, 272, 273, 274, 275, 276, 277, 278, 279, 939, 281, 282, 283, 284, 285, 940, 287, 288, 289, 857, 291, 292, 293, 294, 295, 296, 297, 298, 299, 300, 301, 302, 303, 304, 305, 306, 307, 308, 309, 310, 311, 312, 313, 314, 315, 316, 317, 318, 319, 320, 321, 322, 323, 324, 325, 326, 327, 328, 329, 330, 331, 332, 333, 334, 335, 336, 337, 338, 339, 340, 341, 342, 343, 344, 345, 346, 347, 348, 349, 350, 351, 352, 858, 354, 355, 859, 357, 358, 359, 360, 361, 362, 363, 364, 365, 366, 367, 368, 369, 370, 371, 372, 373, 374, 860, 376, 377, 378, 379, 380, 381, 382, 383, 384, 385, 386, 387, 388, 389, 390, 391, 392, 393, 394, 395, {"Ubuntu": [396, 397, 398, 399, 400]}, {"Science": [401, 402, 403, 404, 405]}, {"Music": [406, 407, 408, 409, 410, 411, 412]}, {"NYTimes": [413]}, {"Test": [414]}, {"Organizer": [415, 416, 417]}, {"Adult": [418, 419, 861, 421]}, {"Test": []}, 422]}]'
        usf.save()
        dupe_folders = usf.folders
        usf.compact()
        compact_folders = usf.folders

        self.assertNotEquals(dupe_folders, compact_folders)

    def test_compact_user_subscription_folders2(self):
        user = User.objects.all()[0]
        usf, _ = UserSubscriptionFolders.objects.get_or_create(user=user)
        usf.folders = '[2, 3, {"Bloglets": [423, 424, 425]}, {"Blogs": [426, 427, 428, 429, 430, {"Photo Blogs": [550, 551, 552, 553, 554, 555, 556]}, {"Photo Blogs": [551, 552, 553, 554, 555, 556]}, {"Travel": [557, 558]}, {"Travel": [557, 559]}, 943, {"Link Blogs": [467, 468, 469, 470, {"Travel": [557, 558]}, {"Travel": [557, 559]}]}, {"Link Blogs": [467, 468, 469, 470, {"Travel": [557, 558]}, {"Travel": [557, 559, 558]}]}]}]'
        usf.save()
        dupe_folders = usf.folders
        usf.compact()
        compact_folders = usf.folders

        self.assertNotEquals(dupe_folders, compact_folders)

    def test_save_feed_chooser(self):
        """Test save_feed_chooser endpoint handles parameters correctly."""
        self.client.login(username="conesus", password="test")

        # Test with approved_feeds - should not raise NameError for approve_all
        response = self.client.post(
            reverse("save-feed-chooser"),
            {"approved_feeds[]": ["1", "2", "3"]},
        )
        content = json.decode(response.content)
        self.assertIn("activated", content)
        self.assertIn("muted", content)
        active = UserSubscription.objects.filter(user__username="conesus", active=True)
        self.assertCountEqual(active.values_list("feed_id", flat=True), [1, 2, 3])

        self.client.post(reverse("save-feed-chooser"), {"mute_all": "true"})
        self.assertFalse(active.exists())

    def test_blank_feed_chooser_after_renewal_preserves_active_sites(self):
        user = User.objects.get(username="conesus")
        self.client.force_login(user)
        Profile.objects.filter(user=user).update(is_premium=True)
        subs = UserSubscription.objects.filter(user=user)
        subs.filter(feed_id__in=[1, 2]).update(active=True)

        # reader.js used to send a null selection when the cached list still showed every site muted.
        self.client.post(
            reverse("save-feed-chooser"), "approved_feeds=", content_type="application/x-www-form-urlencoded"
        )

        self.assertCountEqual(subs.filter(active=True).values_list("feed_id", flat=True), [1, 2])

    def test_feed_chooser_requires_explicit_mute_all_when_no_selected_sites_remain(self):
        user = User.objects.get(username="conesus")
        self.client.force_login(user)
        subs = UserSubscription.objects.filter(user=user)
        subs.filter(feed_id=1).update(active=True)
        for data in (
            {},
            {"mute_all": "false"},
            {"approved_feeds": ["999999"]},
            {"approved_feeds": ["invalid"]},
            {"mute_all": "true", "approved_feeds[]": ["2"]},
        ):
            with self.subTest(data=data):
                response = self.client.post(reverse("save-feed-chooser"), data)
                self.assertTrue(subs.filter(feed_id=1, active=True).exists())
                self.assertEqual(response.json()["code"], -1)

    def test_feed_chooser_stale_ids_preserve_teammate_personal_sites_when_team_site_active(self):
        """A teammate with an active team site and only unknown chooser IDs keeps their personal sites active."""
        from apps.team.grants import activate_team
        from apps.team.models import Team, TeamFeed, TeamFolder, TeamMember

        owner = User.objects.create_user(username="chooser_team_owner", password="test")
        Profile.objects.filter(user=owner).update(is_premium=True, is_pro=True)
        member = User.objects.get(username="conesus")
        team = Team.objects.create(name="Chooser Desk", slug="chooser-desk", owner=owner, plan=Team.PLAN_TEAM)
        activate_team(team)
        TeamMember.objects.get_or_create(
            team=team,
            user=member,
            defaults={"role": TeamMember.ROLE_MEMBER, "status": TeamMember.STATUS_ACTIVE},
        )
        folder = TeamFolder.objects.create(team=team, title="Desk")
        team_feed = Feed.objects.get(pk=2)
        TeamFeed.objects.create(team=team, team_folder=folder, feed=team_feed)
        UserSubscription.objects.get_or_create(user=owner, feed=team_feed, defaults={"active": True})
        subs = UserSubscription.objects.filter(user=member)
        subs.filter(feed_id__in=[1, 2]).update(active=True)

        self.client.force_login(member)
        response = self.client.post(reverse("save-feed-chooser"), {"approved_feeds": ["999999"]})
        self.assertEqual(response.json()["code"], -1)
        self.assertTrue(subs.filter(feed_id=1, active=True).exists())
        self.assertTrue(subs.filter(feed_id=2, active=True).exists())

    def test_save_feed_chooser_approve_all(self):
        """Test save_feed_chooser with approve_all parameter."""
        self.client.login(username="conesus", password="test")

        # Test with approve_all=true - should skip safety check logging
        response = self.client.post(
            reverse("save-feed-chooser"),
            {"approved_feeds[]": ["1"], "approve_all": "true"},
        )
        content = json.decode(response.content)
        self.assertIn("activated", content)
        self.assertIn("muted", content)

    def test_add_folder_case_insensitive(self):
        """Creating a folder with different case should not create a duplicate."""
        self.client.login(username="conesus", password="test")

        response = self.client.get(reverse("load-feeds"))
        feeds = json.decode(response.content)
        # Initial state has a "Tech" folder
        tech_count = sum(1 for f in feeds["folders"] if isinstance(f, dict) and "Tech" in f)
        self.assertEqual(tech_count, 1)

        # Try to create "tech" (lowercase) via model - should not create a duplicate
        usf = UserSubscriptionFolders.objects.get(user__username="conesus")
        usf.add_folder("", "tech")

        response = self.client.get(reverse("load-feeds"))
        feeds = json.decode(response.content)
        # Should still only have one Tech folder (case-insensitive dedup)
        tech_folders = [
            f for f in feeds["folders"] if isinstance(f, dict) and any(k.lower() == "tech" for k in f)
        ]
        self.assertEqual(len(tech_folders), 1)

    def test_delete_feed_substring_folder(self):
        """Deleting a feed from 'Tech' should not affect 'Deep Tech'."""
        self.client.login(username="conesus", password="test")

        response = self.client.get(reverse("load-feeds"))
        feeds = json.decode(response.content)
        # Initial: Tech has [1, 4, 5, {Deep Tech: [6, 7]}], feed 1 is also top-level
        self.assertEqual(
            feeds["folders"], [{"Tech": [1, 4, 5, {"Deep Tech": [6, 7]}]}, 2, 3, 8, 9, {"Blogs": [8, 9]}, 1]
        )

        # Manually set up folders with a feed in both "Tech" and "Deep Tech"
        usf = UserSubscriptionFolders.objects.get(user__username="conesus")
        usf.folders = json.encode([{"Tech": [1, 4, {"Deep Tech": [1, 6, 7]}]}, 2, 3, {"Blogs": [8, 9]}])
        usf.save()

        # Delete feed 1 from "Tech" - should NOT affect "Deep Tech"
        response = self.client.post(reverse("delete-feed"), {"feed_id": 1, "in_folder": "Tech"})
        self.assertEqual(json.decode(response.content)["code"], 1)

        response = self.client.get(reverse("load-feeds"))
        feeds = json.decode(response.content)
        # Feed 1 should be removed from Tech but remain in Deep Tech
        tech_folder = [f for f in feeds["folders"] if isinstance(f, dict) and "Tech" in f][0]
        self.assertNotIn(1, tech_folder["Tech"])
        deep_tech = [f for f in tech_folder["Tech"] if isinstance(f, dict) and "Deep Tech" in f][0]
        self.assertIn(1, deep_tech["Deep Tech"])

    def test_delete_feed__stale_in_folder(self):
        """A stale/mismatched in_folder must still delete the feed, not silently no-op."""
        self.client.login(username="conesus", password="test")
        user = User.objects.get(username="conesus")

        usf = UserSubscriptionFolders.objects.get(user=user)
        usf.folders = json.encode([{"Tech": [4, 5]}, 2, 3])
        usf.save()

        # Feed 5 lives in "Tech", but the client sends a folder it is not in.
        self.assertTrue(UserSubscription.objects.filter(user=user, feed=5).exists())
        response = self.client.post(reverse("delete-feed"), {"feed_id": 5, "in_folder": "Nonexistent Folder"})
        self.assertEqual(json.decode(response.content)["code"], 1)

        # The feed is removed from the tree entirely...
        usf = UserSubscriptionFolders.objects.get(user=user)
        self.assertEqual(json.decode(usf.folders), [2, 3, {"Tech": [4]}])
        # ...and the subscription is gone, so the delete actually "stuck".
        self.assertFalse(UserSubscription.objects.filter(user=user, feed=5).exists())

    def test_delete_feed__stale_in_folder_keeps_multiples(self):
        """A stale in_folder removes one placement but keeps the sub if others remain."""
        self.client.login(username="conesus", password="test")
        user = User.objects.get(username="conesus")

        usf = UserSubscriptionFolders.objects.get(user=user)
        usf.folders = json.encode([{"Tech": [5]}, {"Blogs": [5]}, 2, 3])
        usf.save()

        response = self.client.post(reverse("delete-feed"), {"feed_id": 5, "in_folder": "Nonexistent Folder"})
        self.assertEqual(json.decode(response.content)["code"], 1)

        # One placement removed, one remains, subscription preserved.
        usf = UserSubscriptionFolders.objects.get(user=user)

        def _count(items, target):
            n = 0
            for item in items:
                if isinstance(item, int):
                    n += 1 if item == target else 0
                elif isinstance(item, dict):
                    for _, kids in item.items():
                        n += _count(kids, target)
            return n

        self.assertEqual(_count(json.decode(usf.folders), 5), 1)
        self.assertTrue(UserSubscription.objects.filter(user=user, feed=5).exists())

    def test_save_feed_order__rejects_stale_shrink(self):
        """A reorder tree missing most subscribed feeds is rejected, not saved."""
        self.client.login(username="conesus", password="test")
        user = User.objects.get(username="conesus")

        usf = UserSubscriptionFolders.objects.get(user=user)
        original = usf.folders

        response = self.client.post(reverse("save-feed-order"), {"folders": json.encode([1, 2, 3])})
        result = json.decode(response.content)
        self.assertEqual(result["code"], -1)

        # The stored organization is left untouched.
        usf = UserSubscriptionFolders.objects.get(user=user)
        self.assertEqual(usf.folders, original)

    def test_save_feed_order__accepts_full_reorder(self):
        """A reorder that preserves all subscribed feeds is saved normally."""
        self.client.login(username="conesus", password="test")
        user = User.objects.get(username="conesus")

        subscribed = sorted(UserSubscription.objects.filter(user=user).values_list("feed_id", flat=True))
        new_tree = [{"All": subscribed}]

        response = self.client.post(reverse("save-feed-order"), {"folders": json.encode(new_tree)})
        result = json.decode(response.content)
        self.assertNotEqual(result.get("code"), -1)

        usf = UserSubscriptionFolders.objects.get(user=user)
        self.assertEqual(json.decode(usf.folders), new_tree)

    def test_add_url__missing_url_param(self):
        """POST to add_url without 'url' should return error, not crash."""
        self.client.login(username="conesus", password="test")

        response = self.client.post("/reader/add_url", {})
        content = json.decode(response.content)
        self.assertEqual(content["code"], -1)

    @patch("apps.reader.views.UserSubscription.add_subscription")
    def test_add_url__rejects_metadata_ip(self, mock_add_subscription):
        """POST to add_url should reject private/link-local addresses before fetching."""
        self.client.login(username="conesus", password="test")

        response = self.client.post(
            "/reader/add_url",
            {"url": "http://169.254.169.254/latest/meta-data/", "folder": ""},
        )
        content = json.decode(response.content)

        self.assertEqual(content["code"], -1)
        mock_add_subscription.assert_not_called()

    @patch("utils.feed_fetcher.fetch_url_with_scrapingbee", return_value=(None, None))
    @patch("utils.url_safety.requests.request")
    def test_add_url__sign_in_page_cannot_subscribe_to_public_feed(self, request, proxy):
        self.client.login(username="conesus", password="test")
        collection = "https://93.184.216.34/feeds/atom/collections/martian"
        public = Feed.objects.create(feed_address="https://93.184.216.34/feeds/atom/new-releases")

        def publisher(method, url, **kwargs):
            if url == collection:
                return MagicMock(
                    status_code=401,
                    is_redirect=False,
                    headers={"WWW-Authenticate": 'Basic realm="Patrons"'},
                    text=f'<html><link rel="alternate" type="application/atom+xml" href="{public.feed_address}">',
                )
            return MagicMock(
                status_code=200, is_redirect=False, text="<feed><title>New releases</title></feed>"
            )

        request.side_effect = publisher
        with patch.object(Feed, "update", return_value=public), patch.object(
            Feed, "setup_feed_for_premium_subscribers"
        ):
            response = self.client.post("/reader/add_url", {"url": collection, "skip_fetch": True})

        self.assertFalse(UserSubscription.objects.filter(user__username="conesus", feed=public).exists())
        self.assertEqual(json.decode(response.content)["code"], -1)
        proxy.assert_not_called()

    def test_rename_folder_no_substring_match(self):
        """Renaming 'Tech' should not affect 'Deep Tech'."""
        self.client.login(username="conesus", password="test")

        # Set up folders with "Tech" containing "Deep Tech"
        usf = UserSubscriptionFolders.objects.get(user__username="conesus")
        usf.folders = json.encode([{"Tech": [1, {"Deep Tech": [6, 7]}]}, 2, 3])
        usf.save()

        # Rename "Tech" to "Technology" at top level
        response = self.client.post(
            reverse("rename-folder"),
            {"folder_name": "Tech", "new_folder_name": "Technology", "in_folder": ""},
        )
        self.assertEqual(json.decode(response.content)["code"], 1)

        response = self.client.get(reverse("load-feeds"))
        feeds = json.decode(response.content)
        folder_names = [list(f.keys())[0] for f in feeds["folders"] if isinstance(f, dict)]
        self.assertIn("Technology", folder_names)
        self.assertNotIn("Tech", folder_names)
        # Deep Tech should be unchanged
        tech_folder = [f for f in feeds["folders"] if isinstance(f, dict) and "Technology" in f][0]
        nested_names = [list(f.keys())[0] for f in tech_folder["Technology"] if isinstance(f, dict)]
        self.assertIn("Deep Tech", nested_names)

    def test_invalid_folder_move_preserves_tree(self):
        user = User.objects.get(username="conesus")
        self.client.force_login(user)
        tree = [
            {"Reading": [1, {"Later": [6]}, {"Weekend": [8]}]},
            {"Archive": [{"Later": [7]}, {"reading": [9]}]},
        ]
        folders = UserSubscriptionFolders.objects.get(user=user)
        for name, parent, destination in (
            ("Archive", "", "Archive"),  # self
            ("Weekend", "Reading", "Later"),  # ambiguous destination
            ("Reading", "", "Weekend"),  # descendant
            ("Reading", "", "Missing"),  # stale destination
            ("Reading", "", "Archive"),  # sibling name collision
            ("Missing", "", "Archive"),  # stale source
        ):
            with self.subTest(folder=name, parent=parent, destination=destination):
                folders.folders = json.encode(tree)
                folders.save()
                response = self.client.post(
                    reverse("move-folder-to-folder"),
                    {"folder_name": name, "in_folder": parent, "to_folder": destination},
                )
                folders.refresh_from_db()
                self.assertEqual(json.decode(folders.folders), tree)
                body = json.decode(response.content)
                self.assertEqual(body["code"], -1)
                self.assertEqual(body["folders"], tree)

    def test_folder_move_uses_selected_parent_and_keeps_order_when_retried(self):
        user = User.objects.get(username="conesus")
        self.client.force_login(user)
        folders = UserSubscriptionFolders.objects.get(user=user)
        folders.folders = json.encode([{"A": [{"Today": [1]}, 8]}, {"B": [{"Today": [6]}]}, 7])
        folders.save()

        def move(parent, destination):
            response = self.client.post(
                reverse("move-folder-to-folder"),
                {"folder_name": "Today", "in_folder": parent, "to_folder": destination},
            )
            self.assertEqual(json.decode(response.content)["code"], 1)
            folders.refresh_from_db()
            return json.decode(folders.folders)

        self.assertEqual(move("B", ""), [{"A": [{"Today": [1]}, 8]}, {"B": []}, 7, {"Today": [6]}])
        self.assertEqual(move("", "B"), [{"A": [{"Today": [1]}, 8]}, {"B": [{"Today": [6]}]}, 7])
        self.assertEqual(move("A", "A"), [{"A": [{"Today": [1]}, 8]}, {"B": [{"Today": [6]}]}, 7])

    def test_move_folder_paths_disambiguate_identically_named_parents(self):
        user = User.objects.get(username="conesus")
        self.client.force_login(user)
        folders = UserSubscriptionFolders.objects.get(user=user)
        tree = [
            {"News": [{"Queue": [{"Saved": [1]}]}, {"Done": []}]},
            {"Work": [{"Queue": [{"Saved": [6]}]}, {"Done": []}]},
        ]
        folders.folders = json.encode(tree)
        folders.save()
        response = self.client.post(
            reverse("move-folder-to-folder"),
            {"folder_name": "Saved", "in_folder": "Queue", "to_folder": "Done"},
        )
        self.assertEqual(json.decode(response.content)["code"], -1)
        folders.refresh_from_db()
        self.assertEqual(json.decode(folders.folders), tree)

        response = self.client.post(
            reverse("move-folder-to-folder"),
            {
                "folder_name": "Saved",
                "in_folder_path": json.encode(["Work", "Queue"]),
                "to_folder_path": json.encode(["News", "Done"]),
            },
        )
        self.assertEqual(json.decode(response.content)["code"], 1)
        folders.refresh_from_db()
        self.assertEqual(
            json.decode(folders.folders),
            [
                {"News": [{"Queue": [{"Saved": [1]}]}, {"Done": [{"Saved": [6]}]}]},
                {"Work": [{"Queue": []}, {"Done": []}]},
            ],
        )

    def test_move_folder_updates_classifiers(self):
        """Moving a folder to a new parent should update folder-scoped classifier paths."""
        from apps.analyzer.models import MClassifierTag

        self.client.login(username="conesus", password="test")
        user = User.objects.get(username="conesus")

        # Set up folders: "YouTube (no shorts)" at top level with feeds
        usf = UserSubscriptionFolders.objects.get(user=user)
        usf.folders = json.encode([{"YouTube (no shorts)": [1, 6]}, {"YouTube": [7]}, 2, 3])
        usf.save()

        # Create a folder-scoped classifier for "YouTube (no shorts)" (top-level path)
        MClassifierTag.objects(user_id=user.pk, scope="folder").delete()
        MClassifierTag.objects.create(
            user_id=user.pk,
            tag="short videos",
            feed_id=0,
            score=-1,
            social_user_id=0,
            scope="folder",
            folder_name="YouTube (no shorts)",
        )

        # Move "YouTube (no shorts)" into "YouTube"
        response = self.client.post(
            reverse("move-folder-to-folder"),
            {"folder_name": "YouTube (no shorts)", "in_folder": "", "to_folder": "YouTube"},
        )
        self.assertEqual(json.decode(response.content)["code"], 1)

        # Classifier should now have the updated full path
        classifier = MClassifierTag.objects.get(user_id=user.pk, tag="short videos", scope="folder")
        self.assertEqual(classifier.folder_name, "YouTube - YouTube (no shorts)")

        # Clean up
        MClassifierTag.objects(user_id=user.pk, scope="folder").delete()

    def test_move_folder_updates_subfolder_classifiers(self):
        """Moving a folder should also update classifiers on its subfolders."""
        from apps.analyzer.models import MClassifierTag

        self.client.login(username="conesus", password="test")
        user = User.objects.get(username="conesus")

        # Set up folders: "Videos" with subfolder "Shorts" at top level
        usf = UserSubscriptionFolders.objects.get(user=user)
        usf.folders = json.encode([{"Videos": [1, {"Shorts": [6]}]}, {"Archive": [7]}, 2])
        usf.save()

        # Create classifiers on both "Videos" and "Videos - Shorts"
        MClassifierTag.objects(user_id=user.pk, scope="folder").delete()
        MClassifierTag.objects.create(
            user_id=user.pk,
            tag="tag1",
            feed_id=0,
            score=-1,
            social_user_id=0,
            scope="folder",
            folder_name="Videos",
        )
        MClassifierTag.objects.create(
            user_id=user.pk,
            tag="tag2",
            feed_id=0,
            score=-1,
            social_user_id=0,
            scope="folder",
            folder_name="Videos - Shorts",
        )

        # Move "Videos" into "Archive"
        response = self.client.post(
            reverse("move-folder-to-folder"),
            {"folder_name": "Videos", "in_folder": "", "to_folder": "Archive"},
        )
        self.assertEqual(json.decode(response.content)["code"], 1)

        # Both classifiers should have updated paths
        c1 = MClassifierTag.objects.get(user_id=user.pk, tag="tag1", scope="folder")
        self.assertEqual(c1.folder_name, "Archive - Videos")
        c2 = MClassifierTag.objects.get(user_id=user.pk, tag="tag2", scope="folder")
        self.assertEqual(c2.folder_name, "Archive - Videos - Shorts")

        # Clean up
        MClassifierTag.objects(user_id=user.pk, scope="folder").delete()

    def test_rename_nested_folder_updates_classifiers(self):
        """Renaming a nested folder should update classifier paths using full paths."""
        from apps.analyzer.models import MClassifierTag

        self.client.login(username="conesus", password="test")
        user = User.objects.get(username="conesus")

        # Set up nested folders: "Parent" > "Child"
        usf = UserSubscriptionFolders.objects.get(user=user)
        usf.folders = json.encode([{"Parent": [1, {"Child": [6, 7]}]}, 2, 3])
        usf.save()

        # Create a folder-scoped classifier with the full nested path
        MClassifierTag.objects(user_id=user.pk, scope="folder").delete()
        MClassifierTag.objects.create(
            user_id=user.pk,
            tag="boring",
            feed_id=0,
            score=-1,
            social_user_id=0,
            scope="folder",
            folder_name="Parent - Child",
        )

        # Rename "Child" to "NewChild" inside "Parent"
        response = self.client.post(
            reverse("rename-folder"),
            {"folder_name": "Child", "new_folder_name": "NewChild", "in_folder": "Parent"},
        )
        self.assertEqual(json.decode(response.content)["code"], 1)

        # Classifier should have the updated path
        classifier = MClassifierTag.objects.get(user_id=user.pk, tag="boring", scope="folder")
        self.assertEqual(classifier.folder_name, "Parent - NewChild")

        # Clean up
        MClassifierTag.objects(user_id=user.pk, scope="folder").delete()


class Test_StoryReadStatus(SimpleTestCase):
    def setUp(self):
        self.user = User(pk=-uuid4().int, username=f"read-status-{uuid4().hex}")
        self.user.profile = Profile(user=self.user)
        self.subscriptions = []
        for lookup in (
            patch.object(User.objects, "get", return_value=self.user),
            patch.object(UserSubscription, "subs_for_feeds", return_value=self.subscriptions),
        ):
            lookup.start()
            self.addCleanup(lookup.stop)
        pool = redis.ConnectionPool(**dict(settings.REDIS_STORY_HASH_POOL.connection_kwargs, db=10))
        self.r = redis.Redis(connection_pool=pool)
        self.addCleanup(self.r.delete, f"RS:{self.user.pk}", f"RS:{self.user.pk}:1", f"lRS:{self.user.pk}")
        retention = patch.object(Feed, "days_of_story_hashes_for_feed", return_value=14)
        retention.start()
        self.addCleanup(retention.stop)

    def test_status_follows_the_signed_in_users_explicit_marks(self):
        url = reverse("story-read-status")
        view = resolve(url).func
        story_hash = f"1:{uuid4().hex[:6]}"
        now = datetime.datetime.now()
        self.subscriptions.append(
            UserSubscription(user=self.user, feed_id=1, mark_read_date=now - datetime.timedelta(days=1))
        )
        self.r.zadd("zF:1", {story_hash: now.timestamp()})
        self.addCleanup(self.r.zrem, "zF:1", story_hash)
        request = RequestFactory().get(url, {"story_hash": story_hash, "user_id": 4})
        request.user = AnonymousUser()
        self.assertEqual(view(request).status_code, 403)
        request.user = self.user
        with self.settings(REDIS_STORY_HASH_POOL=self.r.connection_pool):
            RUserStory.mark_read(self.user.pk, 1, story_hash, r=self.r, aggregated=True)
            response = view(request)
            self.assertEqual(json.decode(response.content)["read_status"], 1)
            self.assertIn("no-store", response["Cache-Control"])
            for key in [f"RS:{self.user.pk}", f"RS:{self.user.pk}:1"]:
                self.r.srem(key, story_hash)
                self.assertEqual(json.decode(view(request).content)["read_status"], 1)
                self.r.sadd(key, story_hash)
            RUserStory.mark_unread(self.user.pk, 1, story_hash, r=self.r)
            self.assertEqual(json.decode(view(request).content)["read_status"], 0)
        request = RequestFactory().get(url, {"story_hash": story_hash + "\n"})
        request.user = self.user
        with self.assertRaises(Http404):
            view(request)

    def test_feed_cutoffs_and_manual_unread_are_preserved_while_saved_stories_use_explicit_marks(self):
        url = reverse("story-read-status")
        view = resolve(url).func
        story_hash = f"1:{uuid4().hex[:6]}"
        now = datetime.datetime.now()
        story_date = now - datetime.timedelta(days=20)
        subscription = UserSubscription(
            user=self.user,
            feed_id=1,
            mark_read_date=now - datetime.timedelta(days=30),
            auto_mark_read_days=0,
            needs_unread_recalc=True,
        )
        self.subscriptions.append(subscription)
        self.r.zadd("zF:1", {story_hash: story_date.timestamp()})
        self.addCleanup(self.r.zrem, "zF:1", story_hash)
        self.addCleanup(self.r.delete, f"uU:{self.user.pk}", f"uU:{self.user.pk}:1")

        def read_status(**params):
            request = RequestFactory().get(url, {"story_hash": story_hash, **params})
            request.user = self.user
            return json.decode(view(request).content)["read_status"]

        with self.settings(
            REDIS_STORY_HASH_POOL=self.r.connection_pool, DAYS_OF_UNREAD_FREE=14
        ), patch.object(UserSubscription.objects, "get", return_value=subscription), patch.object(
            MStory, "objects"
        ) as stories:
            stories.return_value.only.return_value.first.return_value = None
            self.assertEqual(read_status(), 1)
            self.assertEqual(read_status(read_context="single_feed"), 1)
            self.assertEqual(read_status(read_context="explicit"), 0)
            self.r.zadd("zF:1", {story_hash: (now - datetime.timedelta(days=3)).timestamp()})
            self.assertEqual(read_status(), 0)
            self.assertEqual(read_status(read_context="single_feed"), 0)
            subscription.mark_read_date = now - datetime.timedelta(days=1)
            self.assertEqual(read_status(), 1)
            RUserUnreadStory.mark_unread(self.user.pk, story_hash, story_date, r=self.r)
            self.assertEqual(read_status(), 0)

    def test_unsubscribed_feed_and_individual_blurblog_use_their_own_read_states(self):
        story_hash = f"1:{uuid4().hex[:6]}"
        sharer = uuid4().int % 1_000_000_000 + 1
        now = datetime.datetime.now()
        socialsub = MSocialSubscription(user_id=self.user.pk, subscription_user_id=sharer, mark_read_date=now)
        self.r.sadd(f"B:{sharer}", story_hash)
        self.r.zadd(f"zB:{sharer}", {story_hash: now.timestamp()})
        self.r.sadd(f"RS:{self.user.pk}", "2:aaaaaa")
        social_reads = f"RS:{self.user.pk}:B:{sharer}"
        self.addCleanup(
            self.r.delete, f"B:{sharer}", f"zB:{sharer}", social_reads, f"zUB:{self.user.pk}:{sharer}"
        )
        url = reverse("story-read-status")

        def status(context):
            request = RequestFactory().get(url, {"story_hash": story_hash, "read_context": context})
            request.user = self.user
            return json.decode(resolve(url).func(request).content)["read_status"]

        with self.settings(
            REDIS_STORY_HASH_POOL=self.r.connection_pool, DAYS_OF_UNREAD_FREE=14
        ), patch.object(
            UserSubscription.objects, "get", side_effect=UserSubscription.DoesNotExist
        ), patch.object(
            MSocialSubscription, "objects"
        ) as socialsubs, patch.object(
            MSharedStory, "objects"
        ) as shares, patch.object(
            MSocialProfile, "objects"
        ) as profiles:
            socialsubs.get.return_value = socialsub
            profile = MSocialProfile(user_id=sharer)
            profiles.return_value.only.return_value.first.return_value = profile
            shares.return_value.only.return_value.first.return_value = MSharedStory(
                story_hash=story_hash, story_date=now
            )
            self.assertEqual(status("single_feed"), 1)
            self.assertEqual(status("explicit"), 0)
            self.assertEqual(status(f"social:{sharer}"), 0)
            self.r.sadd(social_reads, story_hash)
            self.assertEqual(status(f"social:{sharer}"), 1)
            self.assertEqual(status("explicit"), 0)
            self.r.srem(social_reads, story_hash)
            shares.return_value.only.return_value.first.return_value.story_date = now - datetime.timedelta(
                days=4000
            )
            self.assertEqual(status(f"social:{sharer}"), 1)
            profile.private = True
            with self.assertRaises(Http404):
                status(f"social:{sharer}")
            socialsubs.get.side_effect = MSocialSubscription.DoesNotExist
            self.assertEqual(status(f"social:{sharer}"), 1)

    def test_read_invalidation_rechecks_a_clean_cached_unread_feed(self):
        now = datetime.datetime.now()

        def subscription():
            return UserSubscription(
                user=self.user,
                feed_id=1,
                needs_unread_recalc=False,
                unread_count_neutral=2,
                mark_read_date=now - datetime.timedelta(days=1),
                auto_mark_read_days=0,
            )

        writer = subscription()
        reader = subscription()

        def save_subscription(**kwargs):
            if "needs_unread_recalc" in kwargs["update_fields"]:
                reader.needs_unread_recalc = writer.needs_unread_recalc

        hashes = [f"1:{uuid4().hex[:6]}" for _ in range(2)]
        unread_cache = f"zU:{self.user.pk}:1"
        self.r.zadd("zF:1", {story_hash: now.timestamp() for story_hash in hashes})
        self.r.zadd(unread_cache, {story_hash: now.timestamp() for story_hash in hashes})
        self.addCleanup(self.r.zrem, "zF:1", *hashes)
        self.addCleanup(self.r.delete, unread_cache)
        status_url = reverse("story-read-status")
        status_request = RequestFactory().get(
            status_url, {"story_hash": hashes[0], "read_context": "single_feed"}
        )
        status_request.user = self.user

        def read_status():
            return json.decode(resolve(status_url).func(status_request).content)["read_status"]

        observed = []
        publish = redis.Redis.publish

        def publish_and_observe(client, channel, message):
            result = publish(client, channel, message)
            if channel == self.user.username and message.startswith("story:invalidate:"):
                observed.append(read_status())
            return result

        mark_url = reverse("mark-story-hashes-as-read")
        request = RequestFactory().post(mark_url, {"story_hash": hashes})
        request.user = self.user
        with self.settings(REDIS_STORY_HASH_POOL=self.r.connection_pool), patch.object(
            UserSubscription.objects, "filter", return_value=[writer]
        ), patch.object(UserSubscription.objects, "get", return_value=reader), patch.object(
            writer, "save", side_effect=save_subscription
        ), patch.object(
            MStory, "objects"
        ) as stories, patch.object(
            redis.Redis, "publish", publish_and_observe
        ):
            stories.return_value.only.return_value.first.return_value = None
            self.assertEqual(read_status(), 0)
            self.assertEqual(json.decode(resolve(mark_url).func(request).content)["code"], 1)
            self.assertEqual(observed, [1])

    def test_legacy_read_echoes_and_overlapping_unread_precede_one_postcommit_invalidation(self):
        hashes = ["1:abc123", "1:def456"]
        ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        subscriber = ps.pubsub()
        self.addCleanup(subscriber.close)
        subscriber.subscribe(self.user.username)
        self.assertEqual(subscriber.get_message(timeout=2)["type"], "subscribe")
        markers = self.r.pipeline()
        commit = markers.execute

        def overlap_then_commit():
            for story_hash in hashes:
                self.assertEqual(subscriber.get_message(timeout=1)["data"], f"story:read:{story_hash}")
            RUserStory.mark_unread(self.user.pk, 1, hashes[0], r=self.r, username=self.user.username, ps=ps)
            self.assertEqual(subscriber.get_message(timeout=1)["data"], f"story:unread:{hashes[0]}")
            self.assertFalse(self.r.sismember(f"RS:{self.user.pk}", hashes[0]))
            return commit()

        self.user.profile.is_archive = True
        RUserUnreadStory.mark_unread(self.user.pk, hashes[0], datetime.datetime.now(), r=self.r)
        self.addCleanup(self.r.delete, f"uU:{self.user.pk}", f"uU:{self.user.pk}:1")
        write_read_marks = RUserStory.mark_story_hashes_read
        clear_manual_unreads = RUserUnreadStory.mark_read

        def write_batch(user_id, story_hashes, username):
            with patch.object(self.r, "pipeline", return_value=markers), patch.object(
                markers, "execute", side_effect=overlap_then_commit
            ):
                return write_read_marks(user_id, story_hashes, username, r=self.r, s=self.r)

        def clear_archive_marks(user_id, story_hashes):
            self.assertIsNotNone(self.r.zscore(f"uU:{user_id}:1", hashes[0]))
            self.assertIsNone(subscriber.get_message(timeout=0.1))
            clear_manual_unreads(user_id, story_hashes, r=self.r)

        url = reverse("mark-story-hashes-as-read")
        request = RequestFactory().post(url, {"story_hash": hashes})
        request.user = self.user
        with self.settings(REDIS_STORY_HASH_POOL=self.r.connection_pool), patch.object(
            RUserStory, "mark_story_hashes_read", side_effect=write_batch
        ), patch.object(RUserUnreadStory, "mark_read", side_effect=clear_archive_marks), patch.object(
            UserSubscription.objects, "filter", return_value=[MagicMock()]
        ):
            self.assertEqual(json.decode(resolve(url).func(request).content)["code"], 1)
        self.assertEqual(subscriber.get_message(timeout=1)["data"], "feed:1")
        self.assertEqual(subscriber.get_message(timeout=1)["data"], "story:invalidate:" + ",".join(hashes))
        self.assertIsNone(self.r.zscore(f"uU:{self.user.pk}:1", hashes[0]))
        for story_hash in hashes:
            self.assertTrue(self.r.sismember(f"RS:{self.user.pk}", story_hash))
        direct_hash = "1:123abc"
        RUserStory.mark_read(self.user.pk, 1, direct_hash, r=self.r, username=self.user.username, ps=ps)
        self.assertEqual(subscriber.get_message(timeout=1)["data"], f"story:read:{direct_hash}")
        self.assertTrue(self.r.sismember(f"RS:{self.user.pk}", direct_hash))


class Test_TrimUserReadStories(TestCase):
    @patch("apps.reader.models.User.objects.get")
    @patch("apps.reader.models.UserSubscription.objects.filter")
    @patch("apps.reader.models.redis.Redis")
    def test_concurrent_cleanups_use_distinct_temp_keys(self, mock_redis_class, mock_filter, mock_get_user):
        user_id = 123
        mock_get_user.return_value = MagicMock(username="reader")
        mock_filter.return_value.only.return_value = [MagicMock(feed_id=i) for i in range(101)]

        mock_redis = mock_redis_class.return_value
        mock_redis.smembers.return_value = {"999:abcdef"}
        mock_redis.exists.return_value = True
        mock_redis.scard.return_value = 0

        UserSubscription.trim_user_read_stories(user_id)
        UserSubscription.trim_user_read_stories(user_id)

        first_temp_key = mock_redis.sunionstore.call_args_list[0].args[0]
        second_temp_key = mock_redis.sunionstore.call_args_list[2].args[0]
        self.assertNotEqual(first_temp_key, second_temp_key)

    @patch("apps.reader.models.User.objects.get")
    @patch("apps.reader.models.UserSubscription.objects.filter")
    @patch("apps.reader.models.redis.Redis")
    def test_missing_union_temp_key_clears_stale_aggregate(
        self, mock_redis_class, mock_filter, mock_get_user
    ):
        user_id = 123
        aggregate_key = "RS:%s" % user_id
        mock_get_user.return_value = MagicMock(username="reader")
        mock_filter.return_value.only.return_value = [MagicMock(feed_id=i) for i in range(101)]

        mock_redis = mock_redis_class.return_value
        mock_redis.smembers.return_value = {"999:abcdef"}
        mock_redis.exists.return_value = False
        mock_redis.rename.side_effect = redis.ResponseError("no such key")
        mock_redis.scard.return_value = 0

        UserSubscription.trim_user_read_stories(user_id)

        mock_redis.delete.assert_called_once_with(aggregate_key)
        mock_redis.rename.assert_not_called()


class Test_ReaderFolderMoveLock(TransactionTestCase):
    """Cross-connection SELECT FOR UPDATE NOWAIT test requires committed transactions (apps/reader/test_reader.py)."""

    fixtures = [
        "apps/rss_feeds/fixtures/initial_data.json",
        "apps/rss_feeds/fixtures/rss_feeds.json",
        "subscriptions.json",
        "apps/rss_feeds/fixtures/gawker1.json",
    ]

    def test_overlapping_folder_move_waits_for_classifier_update(self):
        from contextlib import closing

        from django.db import connection
        from psycopg2.errors import LockNotAvailable
        from pymongo.errors import OperationFailure

        user = User.objects.get(username="conesus")
        self.client.force_login(user)
        folders = UserSubscriptionFolders.objects.get(user=user)
        folders.folders = json.encode([{"Reading": [1]}, {"Archive": []}])
        folders.save()

        def fail_classifier_write(*args, **kwargs):
            # A second move uses the same row lock in views.py. NOWAIT makes the overlap deterministic.
            with closing(connection.get_new_connection(connection.get_connection_params())) as competing:
                with competing.cursor() as cursor, self.assertRaises(LockNotAvailable):
                    cursor.execute(
                        f"SELECT 1 FROM {folders._meta.db_table} WHERE id = %s FOR UPDATE NOWAIT",
                        [folders.pk],
                    )
            raise OperationFailure("classifier store is unavailable")

        with patch("apps.reader.views.move_folder_path", fail_classifier_write):
            response = self.client.post(
                reverse("move-folder-to-folder"),
                {"folder_name": "Reading", "to_folder": "Archive"},
            )

        body = json.decode(response.content)
        self.assertEqual(body["code"], 1)
        self.assertIn("training", body["message"])
        folders.refresh_from_db()
        self.assertEqual(json.decode(folders.folders), [{"Archive": [{"Reading": [1]}]}])
