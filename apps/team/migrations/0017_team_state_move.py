import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("team", "0016_team_parked_sites"),
    ]

    operations = [
        migrations.AddField(
            model_name="team",
            name="state_user",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.CreateModel(
            name="TeamStateMove",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("phase", models.CharField(default="copy", max_length=8)),
                ("cursor", models.BigIntegerField(blank=True, null=True)),
                ("kept_feed_ids", models.JSONField(blank=True, default=list)),
                ("dropped_feed_ids", models.JSONField(blank=True, default=list)),
                ("saver_ids", models.JSONField(blank=True, default=list)),
                ("flipped_date", models.DateTimeField(blank=True, null=True)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                ("progress_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "from_user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "team",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE, related_name="+", to="team.team"
                    ),
                ),
                (
                    "to_user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
        ),
    ]
