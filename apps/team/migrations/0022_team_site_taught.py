import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """0022: when a read state of a team site began to teach the team's relevance after a time it was read only in
    personal folders (TeamSiteTaught), a new table, and whether a team keeps any such rows (Team.keeps_taught_since), a
    nullable column, so the release before this one inserts teams as it did and reads neither."""

    dependencies = [
        ("rss_feeds", "0015_feed_page_last_read_date"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("team", "0021_team_read_rows"),
    ]

    operations = [
        migrations.AddField(
            model_name="team",
            name="keeps_taught_since",
            field=models.BooleanField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name="TeamSiteTaught",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("taught_since", models.DateTimeField(blank=True, null=True)),
                (
                    "feed",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE, related_name="+", to="rss_feeds.feed"
                    ),
                ),
                (
                    "team",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE, related_name="+", to="team.team"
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
            model_name="teamsitetaught",
            constraint=models.UniqueConstraint(
                fields=("team", "user", "feed"), name="team_site_taught_person"
            ),
        ),
        migrations.AddConstraint(
            model_name="teamsitetaught",
            constraint=models.UniqueConstraint(
                condition=models.Q(user=None), fields=("team", "feed"), name="team_site_taught_team"
            ),
        ),
    ]
