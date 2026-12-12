from django.db import migrations, models


class Migration(migrations.Migration):
    """0033: an index on TeamCharge.subscription_id, which the owner's team dialog looks a subscription's newest charge
    up by (apps/team/client_billing.py subscription_charges). team_teamcharge is new in this release (0029), so it is
    empty when the index is built and a plain index locks nothing anyone waits on."""

    dependencies = [
        ("team", "0032_team_own_plan_credits"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="teamcharge",
            index=models.Index(fields=["subscription_id"], name="team_charge_subscription"),
        ),
    ]
