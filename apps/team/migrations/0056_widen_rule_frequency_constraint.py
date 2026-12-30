# Generated for Step 19 (Alerts and delivery): widens team_notification_rule_frequency to allow min_15.

from django.db import migrations, models


class Migration(migrations.Migration):
    # Widens the allowed frequency values from 5 to 6 (adding min_15); every value accepted by the previous release
    # remains valid, so previous-release code continues running without error during deploy.
    contract_step = (
        "Widens team_notification_rule_frequency CheckConstraint to add min_15; "
        "every value written by the previous release remains valid."
    )

    dependencies = [
        ("team", "0055_team_alerts_delivery"),
    ]

    operations = [
        migrations.AddConstraint(
            model_name="teamnotificationrule",
            constraint=models.CheckConstraint(
                check=models.Q(
                    frequency__in=("immediately", "min_15", "hour_1", "hour_6", "hour_12", "hour_24")
                ),
                name="team_notification_rule_frequency",
            ),
        ),
    ]
