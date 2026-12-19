import datetime

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """0029: a table of the Stripe charges that paid for a team's, one per charge, each linked to its payment row and
    keeping its invoice's lines in cents for the receipt (apps/team/models.py TeamCharge). A new table, which no release
    before this one reads. Its foreign key briefly locks profile_paymenthistory, which every payment writes, so the
    migration gives up after five seconds rather than hold payments up behind a long query."""

    dependencies = [
        ("profile", "0038_paymenthistory_identifier_index"),
        ("team", "0028_team_billing_month_lookups"),
    ]

    operations = [
        migrations.RunSQL("SET LOCAL lock_timeout = '5s'", migrations.RunSQL.noop),
        migrations.CreateModel(
            name="TeamCharge",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("charge_id", models.CharField(max_length=100, unique=True)),
                ("invoice_id", models.CharField(max_length=100)),
                ("subscription_id", models.CharField(blank=True, max_length=100, null=True)),
                ("charged_cents", models.IntegerField()),
                ("lines", models.JSONField(default=list)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "payment",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="team_charge",
                        to="profile.paymenthistory",
                    ),
                ),
            ],
        ),
    ]
