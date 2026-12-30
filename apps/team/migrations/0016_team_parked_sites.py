import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("rss_feeds", "0015_feed_page_last_read_date"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("team", "0015_team_view_setting"),
    ]

    operations = [
        migrations.CreateModel(
            name="TeamParking",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                ("progress_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "team",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE, related_name="+", to="team.team"
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="TeamParkedSite",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("mute_expires_at", models.DateTimeField(blank=True, null=True)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "feed",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE, related_name="+", to="rss_feeds.feed"
                    ),
                ),
                (
                    "team",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE, related_name="+", to="team.team"
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "unique_together": {("team", "feed")},
            },
        ),
    ]
