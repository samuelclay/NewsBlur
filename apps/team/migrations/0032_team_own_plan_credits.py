import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    """0032: a table of the plans of team owners' own that ended as credit when their team began billing, whose payment
    rows are still to be ended where the plan ended (apps/team/models.py TeamOwnPlanCredit), and a partial index on
    those not settled yet, for the hourly task (apps/team/payments.py). A new table, which no release before this one
    reads, so it is empty when the index is built. Its foreign key briefly locks auth_user, so the migration gives up
    after five seconds rather than hold sign ins up behind a long query."""

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("team", "0031_team_rate_versions"),
    ]

    operations = [
        migrations.RunSQL("SET LOCAL lock_timeout = '5s'", migrations.RunSQL.noop),
        migrations.CreateModel(
            name="TeamOwnPlanCredit",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("subscription_id", models.CharField(max_length=100, unique=True)),
                ("ended_date", models.DateTimeField()),
                ("settled_date", models.DateTimeField(blank=True, null=True)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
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
                        condition=models.Q(settled_date=None),
                        fields=["created_date"],
                        name="team_own_plan_credit_unsettled",
                    )
                ],
            },
        ),
    ]
