import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """Step 22 (Search and AI): Shared saved searches, company/person/topic entity trackers,
    folder Ask AI Q&A history, team-cached story translations, and encrypted BYOK AI keys.
    All new tables — fully backward-compatible with existing production releases."""

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("team", "0059_team_sources"),
    ]

    operations = [
        migrations.CreateModel(
            name="TeamSavedSearch",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("name", models.CharField(max_length=120)),
                ("query", models.CharField(max_length=300)),
                ("include_transcripts", models.BooleanField(default=True)),
                ("pinned", models.BooleanField(default=False)),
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
                        related_name="saved_searches",
                        to="team.team",
                    ),
                ),
                (
                    "team_folder",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="saved_searches",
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
            name="TeamEntityTracker",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("name", models.CharField(max_length=120)),
                (
                    "kind",
                    models.CharField(
                        choices=[("company", "Company"), ("person", "Person"), ("topic", "Topic")],
                        default="company",
                        max_length=16,
                    ),
                ),
                ("aliases", models.JSONField(default=list)),
                ("notes", models.TextField(blank=True, default="")),
                ("enabled", models.BooleanField(default=True)),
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
                        related_name="entity_trackers",
                        to="team.team",
                    ),
                ),
                (
                    "team_folder",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="entity_trackers",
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
            name="TeamFolderAskHistory",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("question", models.TextField()),
                ("days", models.SmallIntegerField(default=7)),
                ("answer_html", models.TextField(blank=True, default="")),
                ("answer_text", models.TextField(blank=True, default="")),
                ("citations", models.JSONField(default=list)),
                ("story_count", models.IntegerField(default=0)),
                ("model", models.CharField(blank=True, default="", max_length=64)),
                ("used_byok", models.BooleanField(default=False)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "asked_by",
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
                        related_name="folder_asks",
                        to="team.team",
                    ),
                ),
                (
                    "team_folder",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="folder_asks",
                        to="team.teamfolder",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="TeamStoryTranslation",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("story_hash", models.CharField(db_index=True, max_length=64)),
                ("feed_id", models.IntegerField(db_index=True)),
                ("target_language", models.CharField(max_length=32)),
                ("source_language", models.CharField(blank=True, default="", max_length=32)),
                ("translated_title", models.CharField(blank=True, default="", max_length=500)),
                ("translated_html", models.TextField(blank=True, default="")),
                ("model", models.CharField(blank=True, default="", max_length=64)),
                ("used_byok", models.BooleanField(default=False)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "team",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="story_translations",
                        to="team.team",
                    ),
                ),
                (
                    "translated_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"unique_together": {("team", "story_hash", "target_language")}},
        ),
        migrations.CreateModel(
            name="TeamAIKey",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                (
                    "provider",
                    models.CharField(
                        choices=[
                            ("anthropic", "Anthropic"),
                            ("openai", "OpenAI"),
                            ("google", "Google Gemini"),
                            ("xai", "xAI"),
                        ],
                        max_length=24,
                    ),
                ),
                ("sealed_key", models.TextField()),
                ("key_hint", models.CharField(blank=True, default="", max_length=24)),
                ("label", models.CharField(blank=True, default="", max_length=80)),
                ("enabled", models.BooleanField(default=True)),
                ("is_default", models.BooleanField(default=False)),
                ("last_tested_date", models.DateTimeField(blank=True, null=True)),
                ("last_test_ok", models.BooleanField(blank=True, null=True)),
                ("last_test_error", models.CharField(blank=True, default="", max_length=200)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                ("updated_date", models.DateTimeField(auto_now=True)),
                (
                    "team",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="ai_keys",
                        to="team.team",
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
            options={"unique_together": {("team", "provider")}},
        ),
        migrations.AddIndex(
            model_name="teamsavedsearch",
            index=models.Index(fields=["team", "-pinned"], name="team_ssearch_team_pin"),
        ),
        migrations.AddIndex(
            model_name="teamentitytracker",
            index=models.Index(fields=["team", "kind"], name="team_ent_team_kind"),
        ),
        migrations.AddIndex(
            model_name="teamfolderaskhistory",
            index=models.Index(fields=["team", "-created_date"], name="team_ask_team_dt"),
        ),
        migrations.AddIndex(
            model_name="teamstorytranslation",
            index=models.Index(fields=["team", "story_hash"], name="team_trans_team_sh"),
        ),
        migrations.AddIndex(
            model_name="teamaikey",
            index=models.Index(fields=["team", "enabled"], name="team_aikey_team_en"),
        ),
    ]
