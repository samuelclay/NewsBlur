"""Per-teammate opt-out for live folder presence (TeamMember.presence_hidden, nullable). Backward-compatible: one
nullable column on team_teammember."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("team", "0051_team_notices"),
    ]

    operations = [
        migrations.AddField(
            model_name="teammember",
            name="presence_hidden",
            field=models.BooleanField(blank=True, null=True),
        ),
    ]
