"""Fields on TeamMember for "While you were out" (away_since and per-person away_hours threshold, both nullable).
Backward-compatible: two nullable columns on team_teammember."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("team", "0052_team_presence_hidden"),
    ]

    operations = [
        migrations.AddField(
            model_name="teammember",
            name="away_since",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="teammember",
            name="away_hours",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
    ]
