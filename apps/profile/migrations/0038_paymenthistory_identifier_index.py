from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models


class Migration(migrations.Migration):
    # 0038_paymenthistory_identifier_index.py: the index is built concurrently, so payments are written while it builds.
    atomic = False

    dependencies = [
        ("profile", "0037_paymenthistory_sandbox"),
    ]

    operations = [
        AddIndexConcurrently(
            model_name="paymenthistory",
            index=models.Index(
                fields=["payment_identifier"],
                name="payment_identifier_like",
                opclasses=["varchar_pattern_ops"],
            ),
        ),
    ]
