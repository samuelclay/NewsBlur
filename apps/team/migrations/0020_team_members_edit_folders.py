from django.db import migrations, models


class Migration(migrations.Migration):
    """0020: whether a team's members may change its folders as its owner and managers do (Team.members_edit_folders).
    A nullable column, so a team made before it, and every insert that leaves it out, reads as letting them.
    """

    dependencies = [
        ("team", "0019_team_read_undo_read_stories"),
    ]

    operations = [
        migrations.AddField(
            model_name="team",
            name="members_edit_folders",
            field=models.BooleanField(blank=True, null=True),
        ),
    ]
