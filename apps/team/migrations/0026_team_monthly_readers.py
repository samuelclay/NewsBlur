import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """0026: the teammates who read in each span of a team's billing (TeamMonthlyReader), a new table, and the span
    each seat last read in (TeamMember.active_month), a nullable column on the small team_teammember table, so the
    release before this one inserts seats as it did and reads neither."""

    dependencies = [
        ("team", "0025_team_billing_spans_and_seat_stints"),
    ]

    operations = [
        migrations.AddField(
            model_name="teammember",
            name="active_month",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name="TeamMonthlyReader",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("user_id", models.IntegerField()),
                ("username", models.CharField(max_length=150)),
                ("span_start", models.DateTimeField()),
                ("first_read_date", models.DateTimeField()),
                (
                    "team",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="monthly_readers",
                        to="team.team",
                    ),
                ),
            ],
        ),
        migrations.AddConstraint(
            model_name="teammonthlyreader",
            constraint=models.UniqueConstraint(
                fields=("team", "user_id", "span_start"), name="team_monthly_reader_once_per_span"
            ),
        ),
    ]
