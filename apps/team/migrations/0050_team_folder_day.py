"""Time to first read for each team folder (apps/team/models.py TeamFolderDay, apps/team/folder_days.py): a new table,
and the last day counted on each team, a nullable column on team_team. team_team is read with every teammate's seat,
so the lock wait is bounded and the deploy stops rather than queueing those reads behind it."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("team", "0049_team_story_state_since"),
    ]

    operations = [
        migrations.RunSQL("SET LOCAL lock_timeout = '5s'", migrations.RunSQL.noop),
        migrations.AddField(
            model_name="team",
            name="folder_days_through",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name="TeamFolderDay",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("day", models.DateField()),
                ("own", models.JSONField(default=dict)),
                ("tree", models.JSONField(default=dict)),
                (
                    "team",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="folder_days",
                        to="team.team",
                    ),
                ),
                (
                    "team_folder",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="days",
                        to="team.teamfolder",
                    ),
                ),
            ],
            options={
                "unique_together": {("team_folder", "day")},
                "indexes": [models.Index(fields=["team", "day"], name="team_folder_day_team_day")],
            },
        ),
    ]
