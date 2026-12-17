# Generated for Flat-Team Refactor: promotes legacy manager seats and invites to member.

from django.db import migrations


def flatten_roles(apps, schema_editor):
    TeamMember = apps.get_model("team", "TeamMember")
    TeamInvite = apps.get_model("team", "TeamInvite")
    TeamMember.objects.filter(role="manager").update(role="member")
    TeamInvite.objects.filter(role="manager").update(role="member")


class Migration(migrations.Migration):
    dependencies = [
        ("team", "0056_widen_rule_frequency_constraint"),
    ]

    operations = [
        migrations.RunPython(flatten_roles, migrations.RunPython.noop),
    ]
