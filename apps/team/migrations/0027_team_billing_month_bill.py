from django.db import migrations, models


class Migration(migrations.Migration):
    """0027: a span of a team's billing is billed or waived (TeamBillingMonth.status, a change of choices with no SQL),
    and keeps each teammate it billed (TeamBillingMonth.shares), a nullable column on the team_teambillingmonth table,
    which no release before this one writes or reads."""

    dependencies = [
        ("team", "0026_team_monthly_readers"),
    ]

    operations = [
        migrations.AlterField(
            model_name="teambillingmonth",
            name="status",
            field=models.CharField(
                choices=[("open", "Open"), ("billed", "Billed"), ("waived", "Waived")],
                default="open",
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="teambillingmonth",
            name="shares",
            field=models.JSONField(blank=True, null=True),
        ),
    ]
