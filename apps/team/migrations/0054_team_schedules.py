"""Coverage and schedules (Step 18): Team.schedules_since, TeamMember.coverage_report, TeamNotificationRule
escalation & on_duty choice, TeamNoticeChoice schedule channel preferences, and new tables TeamSchedule, TeamShift,
TeamTimeOff, TeamHandoffNote, TeamFolderAlert.

Backward-compatible: every column added to an existing table is nullable, lock_timeout bounds ALTER waits on busy
tables, and all other operations create new tables."""

import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("team", "0053_team_away"),
    ]

    operations = [
        migrations.RunSQL("SET LOCAL lock_timeout = '5s'", migrations.RunSQL.noop),
        migrations.AddField(
            model_name="team",
            name="schedules_since",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="teammember",
            name="coverage_report",
            field=models.BooleanField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="teamnoticechoice",
            name="schedule_phone",
            field=models.BooleanField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="teamnoticechoice",
            name="schedule_browser",
            field=models.BooleanField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="teamnoticechoice",
            name="schedule_email",
            field=models.BooleanField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name="teamnotificationrule",
            name="audience",
            field=models.CharField(
                choices=[
                    ("everyone", "Everyone who gets it"),
                    ("assigned", "Assigned teammates"),
                    ("chosen", "Chosen teammates"),
                    ("on_duty", "Whoever is on duty"),
                ],
                default="everyone",
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="teamnotificationrule",
            name="escalate_minutes",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="teamnotificationrule",
            name="escalate_to",
            field=models.CharField(blank=True, max_length=16, null=True),
        ),
        migrations.CreateModel(
            name="TeamSchedule",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                (
                    "kind",
                    models.CharField(
                        choices=[("timetable", "Timetable"), ("rotation", "Rotation")], max_length=16
                    ),
                ),
                ("timezone", models.CharField(default="UTC", max_length=64)),
                ("turn_days", models.PositiveSmallIntegerField(blank=True, null=True)),
                ("turn_minute", models.PositiveSmallIntegerField(blank=True, null=True)),
                ("turn_anchor", models.DateField(blank=True, null=True)),
                ("turn_order", models.JSONField(blank=True, default=list)),
                ("per_turn", models.PositiveSmallIntegerField(default=1)),
                ("turn_announced", models.IntegerField(blank=True, null=True)),
                ("turn_override_until", models.DateTimeField(blank=True, null=True)),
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
                        related_name="schedules",
                        to="team.team",
                    ),
                ),
                (
                    "team_folder",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="schedule",
                        to="team.teamfolder",
                    ),
                ),
                (
                    "turn_override_user",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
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
            name="TeamShift",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("days", models.PositiveSmallIntegerField(default=0)),
                ("date", models.DateField(blank=True, null=True)),
                ("start_minute", models.PositiveSmallIntegerField()),
                ("end_minute", models.PositiveSmallIntegerField()),
                (
                    "schedule",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="shifts",
                        to="team.teamschedule",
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
                "indexes": [models.Index(fields=["schedule", "date"], name="team_shift_schedule_date")],
            },
        ),
        migrations.CreateModel(
            name="TeamTimeOff",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("starts", models.DateField()),
                ("ends", models.DateField(blank=True, null=True)),
                ("covers", models.JSONField(blank=True, default=dict)),
                ("started_date", models.DateTimeField(blank=True, null=True)),
                ("ended_date", models.DateTimeField(blank=True, null=True)),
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
                        related_name="time_off",
                        to="team.team",
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="team_time_off",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(fields=["team", "ended_date"], name="team_time_off_team_ended"),
                    models.Index(fields=["starts"], name="team_time_off_starts"),
                    models.Index(fields=["ends"], name="team_time_off_ends"),
                ],
            },
        ),
        migrations.CreateModel(
            name="TeamHandoffNote",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("text", models.TextField()),
                ("for_user_ids", models.JSONField(blank=True, default=list)),
                ("for_date", models.DateTimeField(blank=True, null=True)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "author",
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
                        related_name="handoff_notes",
                        to="team.team",
                    ),
                ),
                (
                    "team_folder",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="handoff_notes",
                        to="team.teamfolder",
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(fields=["team_folder", "created_date"], name="team_handoff_folder_created")
                ],
            },
        ),
        migrations.CreateModel(
            name="TeamFolderAlert",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("alerted_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "team_folder",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="unread_alerts",
                        to="team.teamfolder",
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
        ),
        migrations.AddConstraint(
            model_name="teamfolderalert",
            constraint=models.UniqueConstraint(
                condition=models.Q(user__isnull=False),
                fields=("team_folder", "user"),
                name="team_folder_alert_one_per_user",
            ),
        ),
        migrations.AddConstraint(
            model_name="teamfolderalert",
            constraint=models.UniqueConstraint(
                condition=models.Q(user__isnull=True),
                fields=("team_folder",),
                name="team_folder_alert_one_shared",
            ),
        ),
    ]
