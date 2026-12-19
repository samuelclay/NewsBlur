import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """0036: a table of the staff refunds of a team charge's unused share, one for each charge, whose amount is kept
    before Stripe is asked, and which the hourly task reads until the team's subscription is confirmed not to renew
    (apps/team/models.py TeamShareRefund, apps/team/stripe_billing.py refund_unused_share). A new table, which no release
    before this one reads, so it is empty when its index is built. Its foreign key briefly locks auth_user, so the
    migration gives up after five seconds rather than hold sign ins up behind a long query."""

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("team", "0035_team_charge_refunded_cents"),
    ]

    operations = [
        migrations.RunSQL("SET LOCAL lock_timeout = '5s'", migrations.RunSQL.noop),
        migrations.CreateModel(
            name="TeamShareRefund",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("charge_id", models.CharField(max_length=100, unique=True)),
                ("subscription_id", models.CharField(max_length=100)),
                ("cents", models.IntegerField()),
                ("refunded_before", models.IntegerField(default=0)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("asked", "Decided, Stripe asked or about to be"),
                            ("refunded", "Refunded and the team ended"),
                        ],
                        default="asked",
                        max_length=16,
                    ),
                ),
                ("refund_id", models.CharField(blank=True, max_length=100, null=True)),
                ("refunded_date", models.DateTimeField(blank=True, null=True)),
                ("renewal_stopped_date", models.DateTimeField(blank=True, null=True)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "team",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE, related_name="+", to="team.team"
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(
                        condition=models.Q(renewal_stopped_date__isnull=True, status="refunded"),
                        fields=["created_date"],
                        name="team_share_refund_renewing",
                    )
                ],
            },
        ),
    ]
