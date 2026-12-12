from django.db import migrations, models


class Migration(migrations.Migration):
    """0031: the rate version a team is billed at and a newer one its owner was told of (Team.rate_version,
    rate_notice_version, rate_notice_date, rate_change_month, rate_price_moved_date, apps/team/rate_changes.py), five
    nullable columns on team_team, which no release before this one writes or reads. An empty rate_version is the first
    version, which every team before this release is billed at (apps/team/rates.py rates_in_force)."""

    dependencies = [
        ("team", "0030_team_billing_month_staff_told"),
    ]

    operations = [
        migrations.AddField(
            model_name="team",
            name="rate_version",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="rate_notice_version",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="rate_notice_date",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="rate_change_month",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="rate_price_moved_date",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
