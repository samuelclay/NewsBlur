from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("team", "0063_team_integrations"),
    ]

    operations = [
        migrations.AddField(
            model_name="teamfoldermember",
            name="granted_by_group_id",
            field=models.IntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="teamfolderaskhistory",
            name="source_feed_ids",
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="teampurchaseorder",
            name="base_rate_cents",
            field=models.IntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="teampurchaseorder",
            name="teammate_rate_cents",
            field=models.IntegerField(blank=True, null=True),
        ),
    ]
