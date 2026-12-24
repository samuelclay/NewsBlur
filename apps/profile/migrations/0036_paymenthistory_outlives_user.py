import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("profile", "0035_profile_is_archive_extra"),
    ]

    operations = [
        # 0036 loosens user to nullable and adds a nullable column, both instant, but each needs a brief
        # exclusive lock on profile_paymenthistory. Give up after 5 seconds rather than queue payments behind it.
        migrations.RunSQL("SET LOCAL lock_timeout = '5s'", migrations.RunSQL.noop),
        migrations.AlterField(
            model_name="paymenthistory",
            name="user",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="payments",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="paymenthistory",
            name="deleted_user_id",
            field=models.IntegerField(blank=True, null=True),
        ),
    ]
