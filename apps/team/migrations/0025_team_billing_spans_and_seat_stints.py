import datetime

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """0025: the spans of each calendar month a team's subscription paid its base for (TeamBillingMonth) and the times
    each person held a seat on an active team (TeamSeatStint), two new tables, and when the subscription billing a team
    began billing it (Team.billed_since), a nullable column, so the release before this one inserts teams as it did and
    reads none of them."""

    dependencies = [
        ("team", "0024_team_rate_agreement"),
    ]

    operations = [
        migrations.AddField(
            model_name="team",
            name="billed_since",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name="TeamBillingMonth",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("span_start", models.DateTimeField()),
                ("span_end", models.DateTimeField()),
                ("payer_id", models.IntegerField()),
                ("billing_reference", models.TextField()),
                (
                    "plan",
                    models.CharField(
                        choices=[("team", "Premium Team"), ("team_enterprise", "Premium Team Enterprise")],
                        max_length=32,
                    ),
                ),
                ("status", models.CharField(choices=[("open", "Open")], default="open", max_length=16)),
                ("rate_version", models.PositiveSmallIntegerField(blank=True, null=True)),
                ("teammate_cents", models.PositiveIntegerField(blank=True, null=True)),
                ("teammates", models.PositiveIntegerField(blank=True, null=True)),
                ("teammates_cents", models.PositiveIntegerField(blank=True, null=True)),
                ("stripe_invoice_id", models.TextField(blank=True, null=True)),
                ("stripe_item_id", models.TextField(blank=True, null=True)),
                ("billed_date", models.DateTimeField(blank=True, null=True)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "team",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="billing_months",
                        to="team.team",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="TeamSeatStint",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("user_id", models.IntegerField()),
                ("start_date", models.DateTimeField()),
                ("end_date", models.DateTimeField(blank=True, null=True)),
                (
                    "team",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE, related_name="+", to="team.team"
                    ),
                ),
            ],
        ),
        migrations.AddConstraint(
            model_name="teambillingmonth",
            constraint=models.UniqueConstraint(
                fields=("team", "span_start"), name="team_billing_month_one_span_per_start"
            ),
        ),
        migrations.AddConstraint(
            model_name="teamseatstint",
            constraint=models.UniqueConstraint(
                condition=models.Q(end_date=None), fields=("team", "user_id"), name="team_seat_stint_one_open"
            ),
        ),
    ]
