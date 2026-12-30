"""When a team first acted on a story (apps/team/models.py Team.story_state_since), a nullable column on team_team,
which isn't one of the busy tables, so the release running now keeps working and the change takes no long lock."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("team", "0048_team_directory_user"),
    ]

    operations = [
        migrations.AddField(
            model_name="team",
            name="story_state_since",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
