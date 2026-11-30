"""Which stories /reader/mark_feed_as_read marks for each direction it is sent (apps/reader/views.py
mark_feed_as_read)."""

import datetime

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase

from apps.reader.models import UserSubscription
from apps.rss_feeds.models import Feed, MStory

# test_mark_feed_read.py: ids no dev account or site has, since tests share one Redis with the dev server.
USER_ID = 900901
FEED_ID = 990000901


class Test_MarkFeedReadDirection(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("marker", "marker@example.com", "password", pk=USER_ID)
        self.feed = Feed.objects.create(
            pk=FEED_ID,
            feed_address="http://example.com/marker.xml",
            feed_link="http://example.com",
            feed_title="Marker Feed",
        )
        self.now = datetime.datetime.utcnow().replace(microsecond=0)
        self.started = self.now - datetime.timedelta(days=2)
        self.sub = UserSubscription.objects.create(
            user=self.user,
            feed=self.feed,
            active=True,
            mark_read_date=self.started,
            last_read_date=self.started,
            unread_count_neutral=3,
        )
        self.stories = [self.make_story(hours_ago) for hours_ago in (6, 3, 1)]
        self.client.login(username="marker", password="password")

    def tearDown(self):
        MStory.objects(story_feed_id=FEED_ID).delete()
        for pool in ("REDIS_STORY_HASH_POOL", "REDIS_FEED_READ_POOL"):
            r = redis.Redis(connection_pool=getattr(settings, pool), decode_responses=True)
            for key in r.scan_iter(match="*:%s*" % FEED_ID, count=1000):
                r.delete(key)

    def make_story(self, hours_ago):
        story_date = self.now - datetime.timedelta(hours=hours_ago)
        story = MStory(
            story_feed_id=FEED_ID,
            story_guid="http://example.com/marker-%s" % hours_ago,
            story_date=story_date,
            story_title="A story",
            story_content="Content",
        )
        story.save()
        return story

    def mark(self, **params):
        response = self.client.post("/reader/mark_feed_as_read", dict(feed_id=FEED_ID, **params))
        self.assertEqual(response.status_code, 200)
        self.sub.refresh_from_db()
        return response.json()

    def test_a_mark_with_an_empty_direction_reads_the_site_through_its_cutoff_as_one_with_no_direction_does(
        self,
    ):
        # test_mark_feed_read.py: the web sends direction empty for a plain mark as read, with the time of the newest
        # story it has loaded as the cutoff. Everything up to that story is read, and nothing after it.
        middle = self.stories[1]
        for sent in ({"direction": ""}, {}):
            with self.subTest(sent=sent):
                self.sub.mark_read_date = self.started
                self.sub.save()
                answer = self.mark(cutoff_timestamp=middle.story_date.strftime("%s"), **sent)
                self.assertEqual(answer["code"], 1)
                self.assertEqual(self.sub.mark_read_date, middle.story_date + datetime.timedelta(seconds=1))

    def test_a_mark_with_an_empty_direction_and_no_cutoff_reads_the_whole_site(self):
        answer = self.mark(cutoff_timestamp=0, direction="")
        self.assertEqual(answer["code"], 1)
        self.assertGreaterEqual(self.sub.mark_read_date, self.stories[-1].story_date)

    def test_a_mark_of_newer_stories_leaves_the_sites_read_date_where_it_was(self):
        middle = self.stories[1]
        answer = self.mark(cutoff_timestamp=middle.story_date.strftime("%s"), direction="newer")
        self.assertEqual(answer["code"], 1)
        self.assertEqual(self.sub.mark_read_date, self.started)
