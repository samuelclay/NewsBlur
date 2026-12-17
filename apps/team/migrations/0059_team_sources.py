import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """Step 21 (Sources): Team library, flat-team site suggestions, team newsletter addresses,
    page change watchers, and team-searchable podcast/video transcripts. All new tables — fully
    backward-compatible with existing production releases."""

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("rss_feeds", "0001_initial"),
        ("team", "0058_team_digests_reports"),
    ]

    operations = [
        migrations.CreateModel(
            name="TeamLibraryEntry",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("feed_address", models.CharField(max_length=764)),
                ("title", models.CharField(blank=True, default="", max_length=200)),
                ("description", models.TextField(blank=True, default="")),
                ("category", models.CharField(blank=True, default="", max_length=80)),
                ("source_kind", models.CharField(blank=True, default="rss", max_length=24)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "feed",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to="rss_feeds.feed",
                    ),
                ),
                (
                    "submitted_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "team",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="library_entries",
                        to="team.team",
                    ),
                ),
            ],
            options={"unique_together": {("team", "feed_address")}},
        ),
        migrations.CreateModel(
            name="TeamSiteSuggestion",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("url", models.CharField(max_length=764)),
                ("title", models.CharField(blank=True, default="", max_length=200)),
                ("note", models.TextField(blank=True, default="")),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("pending", "Pending"),
                            ("approved", "Approved"),
                            ("dismissed", "Dismissed"),
                        ],
                        default="pending",
                        max_length=16,
                    ),
                ),
                ("resolved_date", models.DateTimeField(blank=True, null=True)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "feed",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to="rss_feeds.feed",
                    ),
                ),
                (
                    "resolved_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "suggested_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "team",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="site_suggestions",
                        to="team.team",
                    ),
                ),
                (
                    "team_folder",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="site_suggestions",
                        to="team.teamfolder",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="TeamNewsletterAddress",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("token", models.CharField(max_length=48, unique=True)),
                ("label", models.CharField(blank=True, default="", max_length=120)),
                ("enabled", models.BooleanField(default=True)),
                ("received_count", models.IntegerField(default=0)),
                ("last_received_date", models.DateTimeField(blank=True, null=True)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "default_folder",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to="team.teamfolder",
                    ),
                ),
                (
                    "team",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="newsletter_addresses",
                        to="team.team",
                    ),
                ),
                (
                    "team_folder",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="newsletter_addresses",
                        to="team.teamfolder",
                    ),
                ),
            ],
            options={"unique_together": {("team", "team_folder")}},
        ),
        migrations.CreateModel(
            name="TeamPageWatcher",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("name", models.CharField(max_length=160)),
                ("url", models.CharField(max_length=764)),
                ("css_selector", models.CharField(blank=True, default="", max_length=255)),
                (
                    "check_interval_minutes",
                    models.IntegerField(
                        choices=[
                            (60, "Hourly"),
                            (360, "Every 6 hours"),
                            (1440, "Daily"),
                            (10080, "Weekly"),
                        ],
                        default=360,
                    ),
                ),
                ("min_change_chars", models.IntegerField(default=20)),
                ("enabled", models.BooleanField(default=True)),
                ("last_hash", models.CharField(blank=True, default="", max_length=64)),
                ("last_text", models.TextField(blank=True, default="")),
                ("last_checked_date", models.DateTimeField(blank=True, null=True)),
                ("last_changed_date", models.DateTimeField(blank=True, null=True)),
                ("last_error", models.CharField(blank=True, default="", max_length=300)),
                ("change_count", models.IntegerField(default=0)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                ("updated_date", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "feed",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to="rss_feeds.feed",
                    ),
                ),
                (
                    "team",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="page_watchers",
                        to="team.team",
                    ),
                ),
                (
                    "team_folder",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="page_watchers",
                        to="team.teamfolder",
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="TeamStoryTranscript",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("feed_id", models.IntegerField(db_index=True)),
                ("story_hash", models.CharField(db_index=True, max_length=64)),
                ("story_title", models.CharField(blank=True, default="", max_length=300)),
                ("story_permalink", models.CharField(blank=True, default="", max_length=764)),
                (
                    "media_kind",
                    models.CharField(
                        choices=[("podcast", "Podcast"), ("video", "Video"), ("audio", "Audio")],
                        default="podcast",
                        max_length=16,
                    ),
                ),
                ("media_url", models.CharField(blank=True, default="", max_length=764)),
                ("transcript_text", models.TextField(blank=True, default="")),
                ("segments", models.JSONField(default=list)),
                ("duration_seconds", models.IntegerField(default=0)),
                ("model", models.CharField(blank=True, default="", max_length=64)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "team",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="story_transcripts",
                        to="team.team",
                    ),
                ),
            ],
            options={"unique_together": {("team", "story_hash")}},
        ),
        migrations.AddIndex(
            model_name="teamlibraryentry",
            index=models.Index(fields=["team", "category"], name="team_lib_team_cat"),
        ),
        migrations.AddIndex(
            model_name="teamsitesuggestion",
            index=models.Index(fields=["team", "status"], name="team_sugg_team_st"),
        ),
        migrations.AddIndex(
            model_name="teamnewsletteraddress",
            index=models.Index(fields=["team", "enabled"], name="team_nl_team_en"),
        ),
        migrations.AddIndex(
            model_name="teampagewatcher",
            index=models.Index(fields=["team", "enabled"], name="team_pw_team_en"),
        ),
        migrations.AddIndex(
            model_name="teamstorytranscript",
            index=models.Index(fields=["team", "feed_id"], name="team_tr_team_feed"),
        ),
    ]
