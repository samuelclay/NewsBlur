from django.db import migrations, models


class Migration(migrations.Migration):
    """0038: the work a Reorganize with AI apply of a team's folders, or its undo, leaves for after its commit, kept on
    its record (apps/team/models.py TeamReorganization.pending_work) until it is queued, so the team's hourly task
    queues again what a broker refused or a process that ended left. A nullable column on a table of a few rows a week,
    which the release before this one neither reads nor writes."""

    dependencies = [
        ("team", "0037_team_reorganizations"),
    ]

    operations = [
        migrations.AddField(
            model_name="teamreorganization",
            name="pending_work",
            field=models.JSONField(blank=True, null=True),
        ),
    ]
