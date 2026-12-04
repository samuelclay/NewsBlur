import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """0034: a table of what each team's old owner gets back at a hand over, which a try Stripe failed leaves waiting for
    the hourly task (apps/team/models.py TeamHandOverRefund, apps/team/billing.py), with one record for each hand over
    and a partial index on those still waiting or being tried. A new table, which no release before this one reads, so
    it is empty when the index is built. Its foreign key briefly locks auth_user, so the migration gives up after five
    seconds rather than hold sign ins up behind a long query."""

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("team", "0033_team_charge_subscription_index"),
    ]

    operations = [
        migrations.RunSQL("SET LOCAL lock_timeout = '5s'", migrations.RunSQL.noop),
        migrations.CreateModel(
            name="TeamHandOverRefund",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("reference", models.CharField(max_length=100)),
                ("handed_over_date", models.DateTimeField()),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("waiting", "Waiting for the next try"),
                            ("settling", "Being tried now"),
                            ("settled", "Settled"),
                            ("staff", "Left to staff"),
                        ],
                        default="waiting",
                        max_length=16,
                    ),
                ),
                ("tries", models.PositiveIntegerField(default=0)),
                ("error", models.TextField(blank=True, null=True)),
                ("claimed_date", models.DateTimeField(blank=True, null=True)),
                ("settled_date", models.DateTimeField(blank=True, null=True)),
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
                        condition=models.Q(status__in=("waiting", "settling")),
                        fields=["created_date"],
                        name="team_hand_over_refund_open",
                    )
                ],
            },
        ),
        migrations.AddConstraint(
            model_name="teamhandoverrefund",
            constraint=models.UniqueConstraint(
                fields=("team", "handed_over_date"), name="team_hand_over_refund_once"
            ),
        ),
    ]
