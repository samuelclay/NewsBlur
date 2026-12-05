from django.db import migrations, models


class Migration(migrations.Migration):
    """0028: two partial indexes on the open spans of team_teambillingmonth, by subscription for Stripe's invoice.created
    and by end for the hourly backstop (apps/team/month_bill.py), and a span Stripe could not bill is failed
    (TeamBillingMonth.status, a change of choices with no SQL). The table is new in this release (0025), so it is empty
    when they are built and a plain index locks nothing anyone waits on; no release before this one reads the new
    status."""

    dependencies = [
        ("team", "0027_team_billing_month_bill"),
    ]

    operations = [
        migrations.AlterField(
            model_name="teambillingmonth",
            name="status",
            field=models.CharField(
                choices=[
                    ("open", "Open"),
                    ("billed", "Billed"),
                    ("waived", "Waived"),
                    ("failed", "Failed, for staff to settle"),
                ],
                default="open",
                max_length=16,
            ),
        ),
        migrations.AddIndex(
            model_name="teambillingmonth",
            index=models.Index(
                condition=models.Q(status="open"),
                fields=["billing_reference"],
                name="team_billing_month_open_ref",
            ),
        ),
        migrations.AddIndex(
            model_name="teambillingmonth",
            index=models.Index(
                condition=models.Q(status="open"), fields=["span_end"], name="team_billing_month_open_end"
            ),
        ),
    ]
