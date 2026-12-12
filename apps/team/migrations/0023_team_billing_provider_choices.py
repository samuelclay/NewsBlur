from django.db import migrations, models


class Migration(migrations.Migration):
    """0023: a team is billed through Stripe or comped by staff (apps/team/models.py Team.PROVIDER_CHOICES). The
    choices live only in Django's model state, so the column and its rows stay as they are and no SQL runs."""

    dependencies = [
        ("team", "0022_team_site_taught"),
    ]

    operations = [
        migrations.AlterField(
            model_name="team",
            name="billing_provider",
            field=models.CharField(
                blank=True, choices=[("stripe", "Stripe"), ("comp", "Comp")], max_length=16, null=True
            ),
        ),
    ]
