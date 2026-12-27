from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ("rss_feeds", "0015_feed_page_last_read_date"),
    ]

    operations = [
        # apps/rss_feeds/migrations/0016_feed_feed_link_index.py: Build concurrently so
        # writes to feeds are never blocked while indexing feed_link for Timeless Reads
        # publisher feed resolution.
        AddIndexConcurrently(
            model_name="feed",
            index=models.Index(fields=["feed_link"], name="feeds_feed_link_idx"),
        ),
    ]
