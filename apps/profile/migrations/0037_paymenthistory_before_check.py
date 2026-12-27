from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("profile", "0036_paymenthistory_outlives_user"),
    ]

    operations = [
        # 0037 adds nullable columns, which is instant but needs a brief exclusive lock on
        # profile_paymenthistory. Give up after 5 seconds rather than queue payments behind it.
        migrations.RunSQL("SET LOCAL lock_timeout = '5s'", migrations.RunSQL.noop),
        migrations.AddField(
            model_name="paymenthistory",
            name="plan_before_check",
            field=models.CharField(blank=True, max_length=16, null=True),
        ),
        migrations.AddField(
            model_name="paymenthistory",
            name="expire_before_check",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
