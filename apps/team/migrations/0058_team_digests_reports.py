# Generated for Step 20: Digests and reports (branding, white label, scheduled digests & stats,
# shared daily AI team briefings, and per-folder public pages, RSS/JSON feeds, and intranet widgets).

import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("team", "0057_flatten_team_roles"),
    ]

    operations = [
        migrations.AddField(
            model_name="team",
            name="brand_logo_url",
            field=models.TextField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="brand_accent_color",
            field=models.CharField(blank=True, max_length=16, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="brand_sender_name",
            field=models.CharField(blank=True, max_length=120, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="white_label",
            field=models.BooleanField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="briefing_enabled",
            field=models.BooleanField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="briefing_folder_ids",
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="briefing_hour",
            field=models.SmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="briefing_timezone",
            field=models.CharField(blank=True, max_length=64, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="briefing_email_teammates",
            field=models.BooleanField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name="TeamDigest",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("name", models.CharField(max_length=120)),
                (
                    "layout",
                    models.CharField(
                        choices=[
                            ("magazine", "Magazine"),
                            ("compact", "Compact"),
                            ("executive", "Executive"),
                        ],
                        default="magazine",
                        max_length=24,
                    ),
                ),
                (
                    "cadence",
                    models.CharField(
                        choices=[("daily", "Daily"), ("weekdays", "Weekdays"), ("weekly", "Weekly")],
                        default="weekly",
                        max_length=24,
                    ),
                ),
                ("send_day", models.SmallIntegerField(default=0)),
                ("send_hour", models.SmallIntegerField(default=8)),
                ("timezone", models.CharField(default="UTC", max_length=64)),
                ("max_stories", models.SmallIntegerField(default=20)),
                ("intro_note", models.TextField(blank=True, default="")),
                ("include_ai_summary", models.BooleanField(default=False)),
                ("track_opens_clicks", models.BooleanField(default=True)),
                ("enabled", models.BooleanField(default=True)),
                ("last_sent_date", models.DateTimeField(blank=True, null=True)),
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
                    "team",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="digests",
                        to="team.team",
                    ),
                ),
                (
                    "team_folder",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="digests",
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
            name="TeamDigestRecipient",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("email", models.EmailField(max_length=254)),
                ("name", models.CharField(blank=True, default="", max_length=120)),
                ("unsubscribed", models.BooleanField(default=False)),
                ("unsubscribed_date", models.DateTimeField(blank=True, null=True)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "digest",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="recipients",
                        to="team.teamdigest",
                    ),
                ),
            ],
            options={"unique_together": {("digest", "email")}},
        ),
        migrations.CreateModel(
            name="TeamDigestSend",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("subject", models.CharField(max_length=200)),
                ("story_count", models.IntegerField(default=0)),
                ("recipient_count", models.IntegerField(default=0)),
                ("sent_date", models.DateTimeField(default=datetime.datetime.now)),
                ("ai_summary", models.TextField(blank=True, default="")),
                ("story_hashes", models.JSONField(default=list)),
                (
                    "digest",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="sends",
                        to="team.teamdigest",
                    ),
                ),
                (
                    "team",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="digest_sends",
                        to="team.team",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="TeamDigestEvent",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                (
                    "kind",
                    models.CharField(choices=[("open", "Open"), ("click", "Click")], max_length=16),
                ),
                ("story_hash", models.CharField(blank=True, default="", max_length=64)),
                ("target_url", models.TextField(blank=True, default="")),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "recipient",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="events",
                        to="team.teamdigestrecipient",
                    ),
                ),
                (
                    "send",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="events",
                        to="team.teamdigestsend",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="TeamBriefing",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("briefing_date", models.DateField(db_index=True)),
                ("title", models.CharField(max_length=200)),
                ("summary_html", models.TextField(blank=True, default="")),
                ("sections", models.JSONField(default=list)),
                ("story_count", models.IntegerField(default=0)),
                ("folder_ids", models.JSONField(default=list)),
                ("model", models.CharField(blank=True, default="", max_length=64)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "team",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="briefings",
                        to="team.team",
                    ),
                ),
            ],
            options={"unique_together": {("team", "briefing_date")}},
        ),
        migrations.CreateModel(
            name="TeamFolderPublish",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("public_page_enabled", models.BooleanField(default=False)),
                ("public_page_token", models.CharField(blank=True, max_length=64, null=True, unique=True)),
                ("public_page_slug", models.CharField(blank=True, default="", max_length=80)),
                ("public_page_title", models.CharField(blank=True, default="", max_length=120)),
                ("public_page_description", models.TextField(blank=True, default="")),
                ("feed_enabled", models.BooleanField(default=False)),
                ("feed_token", models.CharField(blank=True, max_length=64, null=True, unique=True)),
                ("widget_enabled", models.BooleanField(default=False)),
                ("widget_token", models.CharField(blank=True, max_length=64, null=True, unique=True)),
                (
                    "widget_theme",
                    models.CharField(
                        choices=[("auto", "Auto"), ("light", "Light"), ("dark", "Dark")],
                        default="auto",
                        max_length=16,
                    ),
                ),
                ("widget_max_stories", models.SmallIntegerField(default=10)),
                ("widget_show_summaries", models.BooleanField(default=True)),
                ("updated_date", models.DateTimeField(auto_now=True)),
                (
                    "team",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="published_folders",
                        to="team.team",
                    ),
                ),
                (
                    "team_folder",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="publish",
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
        migrations.AddIndex(
            model_name="teamdigest",
            index=models.Index(fields=["team", "enabled"], name="team_digest_team_en"),
        ),
        migrations.AddIndex(
            model_name="teamdigestrecipient",
            index=models.Index(fields=["digest", "unsubscribed"], name="team_digest_rcpt_unsub"),
        ),
        migrations.AddIndex(
            model_name="teamdigestsend",
            index=models.Index(fields=["digest", "-sent_date"], name="team_digest_send_dt"),
        ),
        migrations.AddIndex(
            model_name="teamdigestevent",
            index=models.Index(fields=["send", "kind"], name="team_digest_evt_send"),
        ),
        migrations.AddIndex(
            model_name="teamdigestevent",
            index=models.Index(fields=["recipient", "kind"], name="team_digest_evt_rcpt"),
        ),
        migrations.AddIndex(
            model_name="teambriefing",
            index=models.Index(fields=["team", "-briefing_date"], name="team_briefing_team_dt"),
        ),
    ]
