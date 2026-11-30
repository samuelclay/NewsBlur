from django.db import migrations, models


class Migration(migrations.Migration):
    """0019: the kind of a team bulk mark of chosen stories (TeamReadUndo.KIND_READ_STORIES). Only the field's
    choices change, which Postgres never sees."""

    dependencies = [
        ("team", "0018_team_state_move_left_date"),
    ]

    operations = [
        migrations.AlterField(
            model_name="teamreadundo",
            name="kind",
            field=models.CharField(
                choices=[
                    ("read", "Marked read"),
                    ("read_newer", "Newer stories marked read"),
                    ("unread_days", "Last days marked unread"),
                    ("read_stories", "Chosen stories marked read"),
                ],
                max_length=16,
            ),
        ),
    ]
