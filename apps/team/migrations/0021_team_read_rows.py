import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """0021: a teammate's own read state of a team site in a read receipts or personal folder (TeamReadRow), and the
    teams whose own read states have still to be started or ended (TeamReadRowSettling). Two new tables, which the
    release before this one never reads."""

    dependencies = [
        ("rss_feeds", "0015_feed_page_last_read_date"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("team", "0020_team_members_edit_folders"),
    ]

    operations = [
        migrations.CreateModel(
            name="TeamReadRow",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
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
                "unique_together": {("user", "feed")},
            },
        ),
        migrations.AddIndex(
            model_name="teamreadrow",
            index=models.Index(fields=["team", "feed"], name="team_teamre_team_id_8c6ad9_idx"),
        ),
        migrations.CreateModel(
            name="TeamReadRowSettling",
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
    ]
