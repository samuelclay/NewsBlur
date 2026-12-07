import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """0039: a team's notification rules (apps/team/models.py TeamNotificationRule), the teammates a rule with a chosen
    audience reaches, each teammate's choice on a rule, and the test notifications sent, all new tables that no release
    before this one reads; and on team_team, the version the cached rule map is kept under and the owner's five limits
    (apps/team/notify_rules.py LIMITS), nullable columns with no default, which the release before this one neither
    reads nor writes, and which read as NewsBlur's defaults while empty. Adding a column locks team_team for a moment,
    and every Premium Pro account's seat is read from it; the new tables' foreign keys briefly lock auth_user, feeds,
    team_team and team_teamfolder. So the migration gives up after five seconds rather than hold those reads up
    behind a long query."""

    dependencies = [
        ("rss_feeds", "0015_feed_page_last_read_date"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("team", "0038_team_reorganization_pending_work"),
    ]

    operations = [
        migrations.RunSQL("SET LOCAL lock_timeout = '5s'", migrations.RunSQL.noop),
        migrations.CreateModel(
            name="TeamNotificationRule",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                (
                    "trigger",
                    models.CharField(
                        choices=[
                            ("off", "Off"),
                            ("every", "Every new story"),
                            ("focus", "Only Focus stories"),
                        ],
                        max_length=16,
                    ),
                ),
                (
                    "audience",
                    models.CharField(
                        choices=[
                            ("everyone", "Everyone who gets it"),
                            ("assigned", "Assigned teammates"),
                            ("chosen", "Chosen teammates"),
                        ],
                        default="everyone",
                        max_length=16,
                    ),
                ),
                ("phone", models.BooleanField(default=False)),
                ("browser", models.BooleanField(default=False)),
                ("email", models.BooleanField(default=False)),
                ("required", models.BooleanField(default=False)),
                ("required_date", models.DateTimeField(blank=True, null=True)),
                (
                    "frequency",
                    models.CharField(
                        choices=[
                            ("immediately", "immediately"),
                            ("hour_1", "hour_1"),
                            ("hour_6", "hour_6"),
                            ("hour_12", "hour_12"),
                            ("hour_24", "hour_24"),
                        ],
                        default="immediately",
                        max_length=16,
                    ),
                ),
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
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="+",
                        to="rss_feeds.feed",
                    ),
                ),
                (
                    "required_by",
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
        migrations.AddField(
            model_name="team",
            name="channel_fetch_limit",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="channel_hourly_limit",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="notifications_version",
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="notify_fetch_limit",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="notify_hourly_limit",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="source_hourly_limit",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name="TeamNotificationTest",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("everyone", models.BooleanField(default=False)),
                ("recipient_ids", models.JSONField(blank=True, default=list)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "sender",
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
                        on_delete=django.db.models.deletion.CASCADE, related_name="+", to="team.team"
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="TeamNotificationRulePerson",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "rule",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="people",
                        to="team.teamnotificationrule",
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
        ),
        migrations.AddField(
            model_name="teamnotificationrule",
            name="team",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE, related_name="notification_rules", to="team.team"
            ),
        ),
        migrations.AddField(
            model_name="teamnotificationrule",
            name="team_folder",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="notification_rules",
                to="team.teamfolder",
            ),
        ),
        migrations.AddField(
            model_name="teamnotificationrule",
            name="updated_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.CreateModel(
            name="TeamNotificationChoice",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("off", models.BooleanField(default=False)),
                ("phone_off", models.BooleanField(default=False)),
                ("browser_off", models.BooleanField(default=False)),
                ("email_off", models.BooleanField(default=False)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                ("updated_date", models.DateTimeField(auto_now=True)),
                (
                    "rule",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="choices",
                        to="team.teamnotificationrule",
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
        ),
        migrations.AddIndex(
            model_name="teamnotificationtest",
            index=models.Index(fields=["team", "created_date"], name="team_notification_test_team"),
        ),
        migrations.AddIndex(
            model_name="teamnotificationtest",
            index=models.Index(fields=["sender", "created_date"], name="team_notification_test_sender"),
        ),
        migrations.AlterUniqueTogether(
            name="teamnotificationruleperson",
            unique_together={("rule", "user")},
        ),
        migrations.AddConstraint(
            model_name="teamnotificationrule",
            constraint=models.UniqueConstraint(
                condition=models.Q(team_folder__isnull=False),
                fields=("team", "team_folder"),
                name="team_notification_rule_one_per_folder",
            ),
        ),
        migrations.AddConstraint(
            model_name="teamnotificationrule",
            constraint=models.UniqueConstraint(
                condition=models.Q(feed__isnull=False),
                fields=("team", "feed"),
                name="team_notification_rule_one_per_site",
            ),
        ),
        migrations.AddConstraint(
            model_name="teamnotificationrule",
            constraint=models.CheckConstraint(
                check=models.Q(
                    models.Q(("feed__isnull", True), ("team_folder__isnull", False)),
                    models.Q(("feed__isnull", False), ("team_folder__isnull", True)),
                    _connector="OR",
                ),
                name="team_notification_rule_one_place",
            ),
        ),
        migrations.AddConstraint(
            model_name="teamnotificationrule",
            constraint=models.CheckConstraint(
                check=models.Q(frequency__in=("immediately", "hour_1", "hour_6", "hour_12", "hour_24")),
                name="team_notification_rule_frequency",
            ),
        ),
        migrations.AlterUniqueTogether(
            name="teamnotificationchoice",
            unique_together={("rule", "user")},
        ),
    ]
