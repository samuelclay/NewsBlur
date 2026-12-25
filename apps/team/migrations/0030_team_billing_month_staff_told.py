from django.db import migrations, models


class Migration(migrations.Migration):
    """0030: when staff were told of a failed span of a team's billing (TeamBillingMonth.staff_told_date), a nullable
    column on team_teambillingmonth, which no release before this one writes or reads, and a partial index on the
    failed spans not yet told, for the hourly task (apps/team/month_bill.py). The table is new in this release (0025),
    so it is empty when the index is built and a plain index locks nothing anyone waits on."""

    dependencies = [
        ("team", "0029_team_charges"),
    ]

    operations = [
        migrations.AddField(
            model_name="teambillingmonth",
            name="staff_told_date",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddIndex(
            model_name="teambillingmonth",
            index=models.Index(
                condition=models.Q(status="failed", staff_told_date=None),
                fields=["span_end"],
                name="team_billing_month_untold",
            ),
        ),
    ]
