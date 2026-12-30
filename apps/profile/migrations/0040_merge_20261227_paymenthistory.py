# Generated merge migration combining origin/main's 0037_paymenthistory_before_check
# with premium-team-claude's 0039_paymenthistory_identifier_index.

from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("profile", "0037_paymenthistory_before_check"),
        ("profile", "0039_paymenthistory_identifier_index"),
    ]

    operations = []
