# Generated for Step 25: Integrations (Section 19 — Team API keys, MCP/CLI, Zapier/IFTTT/n8n hooks,
# Jira/Linear/Asana/Trello/Notion/Google Sheets/Salesforce/HubSpot connectors, Microsoft Teams, On-duty .ics feed).
# All new columns on existing tables are nullable; all new models are new tables.

import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("team", "0062_team_billing_invoices"),
    ]

    operations = [
        migrations.AddField(
            model_name="team",
            name="calendar_token",
            field=models.CharField(blank=True, db_index=True, max_length=64, null=True),
        ),
        migrations.AlterField(
            model_name="teamchannel",
            name="kind",
            field=models.CharField(
                choices=[
                    ("slack", "Slack"),
                    ("webhook", "Webhook"),
                    ("discord", "Discord"),
                    ("telegram", "Telegram"),
                    ("google_chat", "Google Chat"),
                    ("pagerduty", "PagerDuty"),
                    ("opsgenie", "Opsgenie"),
                    ("email_list", "Email list"),
                    ("ms_teams", "Microsoft Teams"),
                ],
                max_length=16,
            ),
        ),
        migrations.CreateModel(
            name="TeamAPIKey",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("name", models.CharField(max_length=80)),
                ("key_prefix", models.CharField(max_length=20)),
                ("key_hash", models.CharField(max_length=64, unique=True)),
                ("scopes", models.JSONField(default=list)),
                ("folder_ids", models.JSONField(default=list)),
                ("enabled", models.BooleanField(default=True)),
                ("last_used_date", models.DateTimeField(blank=True, null=True)),
                ("request_count", models.IntegerField(default=0)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                ("revoked_date", models.DateTimeField(blank=True, null=True)),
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
                        related_name="api_keys",
                        to="team.team",
                    ),
                ),
            ],
        ),
        migrations.AddIndex(
            model_name="teamapikey",
            index=models.Index(fields=["team", "enabled"], name="team_apikey_team_en"),
        ),
        migrations.CreateModel(
            name="TeamConnector",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                (
                    "provider",
                    models.CharField(
                        choices=[
                            ("jira", "Jira"),
                            ("linear", "Linear"),
                            ("asana", "Asana"),
                            ("trello", "Trello"),
                            ("notion", "Notion"),
                            ("google_sheets", "Google Sheets"),
                            ("salesforce", "Salesforce"),
                            ("hubspot", "HubSpot"),
                        ],
                        max_length=24,
                    ),
                ),
                ("name", models.CharField(max_length=80)),
                ("sealed_credentials", models.TextField(blank=True, default="")),
                ("credential_hint", models.CharField(blank=True, default="", max_length=40)),
                ("config", models.JSONField(default=dict)),
                ("enabled", models.BooleanField(default=True)),
                ("last_pushed_date", models.DateTimeField(blank=True, null=True)),
                ("last_status", models.CharField(blank=True, default="", max_length=32)),
                ("last_error", models.CharField(blank=True, default="", max_length=240)),
                ("push_count", models.IntegerField(default=0)),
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
                        related_name="connectors",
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
        ),
        migrations.AddIndex(
            model_name="teamconnector",
            index=models.Index(fields=["team", "provider"], name="team_conn_team_pr"),
        ),
        migrations.CreateModel(
            name="TeamConnectorPush",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("story_hash", models.CharField(db_index=True, max_length=64)),
                ("story_title", models.CharField(blank=True, default="", max_length=300)),
                ("story_url", models.CharField(blank=True, default="", max_length=764)),
                ("external_id", models.CharField(blank=True, default="", max_length=128)),
                ("external_url", models.CharField(blank=True, default="", max_length=764)),
                ("status", models.CharField(default="ok", max_length=24)),
                ("error", models.CharField(blank=True, default="", max_length=240)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "connector",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="pushes",
                        to="team.teamconnector",
                    ),
                ),
                (
                    "pushed_by",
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
                        related_name="connector_pushes",
                        to="team.team",
                    ),
                ),
            ],
        ),
        migrations.AddIndex(
            model_name="teamconnectorpush",
            index=models.Index(fields=["team", "story_hash"], name="team_cpush_team_sh"),
        ),
        migrations.AddIndex(
            model_name="teamconnectorpush",
            index=models.Index(fields=["connector", "-created_date"], name="team_cpush_conn_dt"),
        ),
        migrations.CreateModel(
            name="TeamAutomationHook",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                (
                    "platform",
                    models.CharField(
                        choices=[
                            ("zapier", "Zapier"),
                            ("ifttt", "IFTTT"),
                            ("n8n", "n8n"),
                            ("custom", "Custom"),
                        ],
                        default="zapier",
                        max_length=16,
                    ),
                ),
                (
                    "event",
                    models.CharField(
                        choices=[
                            ("new_story", "New story"),
                            ("focus_story", "Focus story"),
                            ("story_claimed", "Story claimed"),
                            ("story_flagged", "Story flagged"),
                            ("story_saved", "Story saved"),
                        ],
                        default="new_story",
                        max_length=24,
                    ),
                ),
                ("name", models.CharField(blank=True, default="", max_length=80)),
                ("sealed_target_url", models.TextField()),
                ("target_hint", models.CharField(blank=True, default="", max_length=200)),
                ("enabled", models.BooleanField(default=True)),
                ("trigger_count", models.IntegerField(default=0)),
                ("last_triggered_date", models.DateTimeField(blank=True, null=True)),
                ("last_error", models.CharField(blank=True, default="", max_length=240)),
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
                        related_name="automation_hooks",
                        to="team.team",
                    ),
                ),
                (
                    "team_folder",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="automation_hooks",
                        to="team.teamfolder",
                    ),
                ),
            ],
        ),
        migrations.AddIndex(
            model_name="teamautomationhook",
            index=models.Index(fields=["team", "event", "enabled"], name="team_hook_team_ev"),
        ),
    ]
