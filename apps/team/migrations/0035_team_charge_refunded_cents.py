from django.db import migrations, models


class Migration(migrations.Migration):
    """0035: how much of a team's charge was refunded, kept once staff refunded its unused share, for its receipt
    (apps/team/models.py TeamCharge.refunded_cents, apps/team/stripe_billing.py refund_unused_share). A nullable column
    on team_teamcharge, which is new in this release (0029), so no release before this one writes it."""

    dependencies = [
        ("team", "0034_team_hand_over_refunds"),
    ]

    operations = [
        migrations.AddField(
            model_name="teamcharge",
            name="refunded_cents",
            field=models.IntegerField(blank=True, null=True),
        ),
    ]
