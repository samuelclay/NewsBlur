"""Category models: predefined feed categories for bulk subscription."""

from itertools import groupby

import mongoengine as mongo

from apps.reader.models import UserSubscription, UserSubscriptionFolders
from apps.rss_feeds.models import Feed
from utils import json_functions as json
from utils import log as logging
from utils.feed_functions import add_object_to_folder


class MCategory(mongo.Document):
    title = mongo.StringField()
    description = mongo.StringField()
    feed_ids = mongo.ListField(mongo.IntField())

    meta = {
        "collection": "category",
        "indexes": ["title"],
        "allow_inheritance": False,
    }

    def __str__(self):
        return "%s: %s sites" % (self.title, len(self.feed_ids))

    @classmethod
    def audit(cls):
        categories = cls.objects.all()
        for category in categories:
            logging.info(f" ---> Auditing category: {category} {category.feed_ids}")
            keep_feed_ids = []
            for feed_id in category.feed_ids:
                feed = Feed.get_by_id(feed_id)
                if feed:
                    logging.info(f" \t---> Keeping feed: {feed_id} {feed}")
                    keep_feed_ids.append(feed.pk)
                else:
                    logging.info(f" \t***> Skipping missing feed: {feed_id}")
            category.feed_ids = keep_feed_ids
            category.save()

    @classmethod
    def add(cls, title, description):
        return cls.objects.create(title=title, description=description)

    @classmethod
    def serialize(cls, category=None):
        categories = cls.objects.all()
        if category:
            categories = categories.filter(title=category)

        data = dict(categories=[], feeds={})
        feed_ids = set()
        for category in categories:
            category_output = {
                "title": category.title,
                "description": category.description,
                "feed_ids": category.feed_ids,
            }
            data["categories"].append(category_output)
            feed_ids.update(list(category.feed_ids))

        feeds = Feed.objects.filter(pk__in=feed_ids)
        for feed in feeds:
            data["feeds"][feed.pk] = feed.canonical()

        return data

    @classmethod
    def reload_sites(cls, category_title=None):
        category_sites = MCategorySite.objects.all()
        if category_title:
            category_sites = category_sites.filter(category_title=category_title)

        category_groups = groupby(
            sorted(category_sites, key=lambda c: c.category_title), key=lambda c: c.category_title
        )
        for category_title, sites in category_groups:
            try:
                category = cls.objects.get(title=category_title)
            except cls.DoesNotExist as e:
                print(" ***> Missing category: %s" % category_title)
                continue
            category.feed_ids = [site.feed_id for site in sites]
            category.save()
            print(" ---> Reloaded category: %s" % category)

    @classmethod
    def subscribe(cls, user_id, category_title, folder_title=None):
        """Follow every site in the category, in a top level folder titled folder_title, the category's own title
        unless the caller gives another (apps/categories/views.py)."""
        category = cls.objects.get(title=category_title)
        folder_title = folder_title or category.title

        # Categories can still name feeds that have since been deleted from postgres,
        # and subscribing to one violates the usersubscription feed_id foreign key.
        # Resolve every feed up front so the missing ones are skipped in both loops.
        feeds = []
        for feed_id in category.feed_ids:
            feed = Feed.get_by_id(feed_id)
            if not feed:
                logging.info(" ***> Skipping missing feed in category %s: %s" % (category.title, feed_id))
                continue
            feeds.append(feed)

        for feed in feeds:
            us, _ = UserSubscription.objects.get_or_create(
                feed_id=feed.pk,
                user_id=user_id,
                defaults={
                    "needs_unread_recalc": True,
                    "active": True,
                },
            )

        usf, created = UserSubscriptionFolders.objects.get_or_create(
            user_id=user_id, defaults={"folders": "[]"}
        )

        usf.add_folder("", folder_title)
        folders = json.decode(usf.folders)
        for feed in feeds:
            folders = add_object_to_folder(feed.pk, folder_title, folders)
        usf.folders = json.encode(folders)
        usf.save()
        if feeds:
            from apps.static.acquisition import MUserAcquisition

            MUserAcquisition.record_activation(user_id, method="starter_pack")


class MCategorySite(mongo.Document):
    feed_id = mongo.IntField()
    category_title = mongo.StringField()

    meta = {
        "collection": "category_site",
        "indexes": ["feed_id", "category_title"],
        "allow_inheritance": False,
    }

    def __str__(self):
        feed = Feed.get_by_id(self.feed_id)
        return "%s: %s" % (self.category_title, feed)

    @classmethod
    def add(cls, category_title, feed_id):
        category_site, created = cls.objects.get_or_create(category_title=category_title, feed_id=feed_id)

        if not created:
            print(" ---> Site is already in category: %s" % category_site)
        else:
            MCategory.reload_sites(category_title)
