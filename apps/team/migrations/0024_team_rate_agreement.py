import datetime

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """0024: who agreed to which team rates and maximum team size before a team checkout (TeamRateAgreement), a new
    table, and the agreement the payment billing a team was made under (Team.rate_agreement), a nullable column, so the
    release before this one inserts teams as it did and reads neither."""

    dependencies = [
        ("team", "0023_team_billing_provider_choices"),
    ]

    operations = [
        migrations.CreateModel(
            name="TeamRateAgreement",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("user_id", models.IntegerField(db_index=True)),
                ("username", models.CharField(max_length=150)),
                (
                    "plan",
                    models.CharField(
                        choices=[("team", "Premium Team"), ("team_enterprise", "Premium Team Enterprise")],
                        max_length=32,
                    ),
                ),
                ("rate_version", models.PositiveSmallIntegerField()),
                ("team_base_cents", models.PositiveIntegerField()),
                ("team_teammate_cents", models.PositiveIntegerField()),
                ("enterprise_base_cents", models.PositiveIntegerField()),
                ("enterprise_teammate_cents", models.PositiveIntegerField()),
                ("seat_limit", models.PositiveIntegerField()),
                ("agreed_date", models.DateTimeField(default=datetime.datetime.now)),
                ("checkout_session_id", models.TextField(blank=True, null=True)),
                (
                    "team",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="rate_agreements",
                        to="team.team",
                    ),
                ),
            ],
        ),
        migrations.AddField(
            model_name="team",
            name="rate_agreement",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to="team.teamrateagreement",
            ),
        ),
    ]
