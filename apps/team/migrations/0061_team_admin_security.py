import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """Step 23 (Admin and security): Team groups & Enterprise IdP group sync, Client workspaces, preselected
    invite folders/groups, Premium Team Google/Microsoft OIDC presets, TOTP 2FA, Enterprise SIEM streaming,
    sign-in history, IP allowlist, and data retention. All columns added to existing tables are `null=True` and
    all new models are fresh tables — 100% backward-compatible with running production releases."""

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("team", "0060_team_search_ai"),
    ]

    operations = [
        migrations.AddField(
            model_name="team",
            name="require_two_factor",
            field=models.BooleanField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="social_oidc_provider",
            field=models.CharField(blank=True, max_length=24, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="social_oidc_domain",
            field=models.CharField(blank=True, max_length=255, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="social_oidc_tenant_id",
            field=models.CharField(blank=True, max_length=120, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="ip_allowlist",
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="retention_days",
            field=models.IntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="teaminvite",
            name="folder_ids",
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="teaminvite",
            name="group_ids",
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name="TeamGroup",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("name", models.CharField(max_length=80)),
                ("description", models.CharField(blank=True, default="", max_length=240)),
                ("external_id", models.CharField(blank=True, default="", max_length=128)),
                ("synced_from_idp", models.BooleanField(default=False)),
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
                        related_name="groups",
                        to="team.team",
                    ),
                ),
            ],
            options={"unique_together": {("team", "name")}},
        ),
        migrations.CreateModel(
            name="TeamGroupMember",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "added_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "group",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="members",
                        to="team.teamgroup",
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="team_group_memberships",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"unique_together": {("group", "user")}},
        ),
        migrations.CreateModel(
            name="TeamGroupFolder",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "group",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="folders",
                        to="team.teamgroup",
                    ),
                ),
                (
                    "team_folder",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="shared_groups",
                        to="team.teamfolder",
                    ),
                ),
            ],
            options={"unique_together": {("group", "team_folder")}},
        ),
        migrations.CreateModel(
            name="TeamWorkspace",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("name", models.CharField(max_length=120)),
                ("client_name", models.CharField(blank=True, default="", max_length=120)),
                ("description", models.TextField(blank=True, default="")),
                ("color", models.CharField(blank=True, default="", max_length=16)),
                ("folder_ids", models.JSONField(default=list)),
                ("channel_ids", models.JSONField(default=list)),
                ("member_ids", models.JSONField(default=list)),
                ("group_ids", models.JSONField(default=list)),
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
                        related_name="workspaces",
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
            options={"unique_together": {("team", "name")}},
        ),
        migrations.CreateModel(
            name="UserTwoFactor",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("sealed_secret", models.TextField()),
                ("recovery_code_hashes", models.JSONField(default=list)),
                ("enabled", models.BooleanField(default=False)),
                ("verified_date", models.DateTimeField(blank=True, null=True)),
                ("last_used_step", models.BigIntegerField(blank=True, null=True)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                ("updated_date", models.DateTimeField(auto_now=True)),
                (
                    "user",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="two_factor",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="TeamSignInEvent",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("username", models.CharField(blank=True, default="", max_length=150)),
                ("method", models.CharField(default="password", max_length=32)),
                ("ip_address", models.CharField(blank=True, default="", max_length=64)),
                ("user_agent", models.CharField(blank=True, default="", max_length=300)),
                ("success", models.BooleanField(default=True)),
                ("blocked_reason", models.CharField(blank=True, default="", max_length=64)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "team",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="sign_in_events",
                        to="team.team",
                    ),
                ),
                (
                    "user",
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
            name="TeamSIEMStream",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("endpoint_url", models.CharField(max_length=764)),
                ("sealed_token", models.TextField(blank=True, default="")),
                ("token_hint", models.CharField(blank=True, default="", max_length=24)),
                (
                    "format",
                    models.CharField(
                        choices=[("json", "JSON"), ("cef", "CEF")], default="json", max_length=16
                    ),
                ),
                ("enabled", models.BooleanField(default=True)),
                ("last_sent_date", models.DateTimeField(blank=True, null=True)),
                ("last_status_code", models.IntegerField(blank=True, null=True)),
                ("last_error", models.CharField(blank=True, default="", max_length=240)),
                ("events_sent", models.IntegerField(default=0)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                ("updated_date", models.DateTimeField(auto_now=True)),
                (
                    "team",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="siem_stream",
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
            model_name="teamgroup",
            index=models.Index(fields=["team", "external_id"], name="team_grp_team_ext"),
        ),
        migrations.AddIndex(
            model_name="teamworkspace",
            index=models.Index(fields=["team", "name"], name="team_ws_team_nm"),
        ),
        migrations.AddIndex(
            model_name="teamsigninevent",
            index=models.Index(fields=["team", "-created_date"], name="team_signin_team_dt"),
        ),
    ]
