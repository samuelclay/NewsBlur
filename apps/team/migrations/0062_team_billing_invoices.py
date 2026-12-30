# Generated for Step 24: More billing (Section 18 — Pay by invoice / purchase order & Tax IDs on invoices).
# All new columns on Team are nullable for backward-compatible deploys; TeamTaxID and TeamPurchaseOrder are new tables.

import datetime

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("team", "0061_team_admin_security"),
    ]

    operations = [
        migrations.AddField(
            model_name="team",
            name="billing_company_name",
            field=models.CharField(blank=True, max_length=200, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="billing_email",
            field=models.EmailField(blank=True, max_length=254, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="billing_address",
            field=models.TextField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="billing_po_number",
            field=models.CharField(blank=True, max_length=80, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="billing_method",
            field=models.CharField(blank=True, max_length=16, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="billing_net_days",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="team",
            name="billing_notes",
            field=models.TextField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name="TeamTaxID",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("tax_type", models.CharField(max_length=32)),
                ("value", models.CharField(max_length=100)),
                ("stripe_tax_id", models.CharField(blank=True, default="", max_length=64)),
                ("verification_status", models.CharField(blank=True, default="unverified", max_length=24)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                (
                    "added_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "team",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="tax_ids",
                        to="team.team",
                    ),
                ),
            ],
            options={
                "unique_together": {("team", "tax_type", "value")},
            },
        ),
        migrations.AddIndex(
            model_name="teamtaxid",
            index=models.Index(fields=["team", "tax_type"], name="team_taxid_team_tp"),
        ),
        migrations.CreateModel(
            name="TeamPurchaseOrder",
            fields=[
                (
                    "id",
                    models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID"),
                ),
                ("invoice_number", models.CharField(max_length=40, unique=True)),
                ("po_number", models.CharField(blank=True, default="", max_length=80)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("requested", "Requested"),
                            ("issued", "Issued"),
                            ("paid", "Paid"),
                            ("void", "Void"),
                        ],
                        default="requested",
                        max_length=16,
                    ),
                ),
                ("amount_cents", models.IntegerField(default=0)),
                ("currency", models.CharField(default="usd", max_length=8)),
                ("seat_count", models.PositiveIntegerField(default=1)),
                ("billing_months", models.PositiveSmallIntegerField(default=1)),
                ("net_days", models.PositiveSmallIntegerField(default=30)),
                ("due_date", models.DateField(blank=True, null=True)),
                ("period_start", models.DateField(blank=True, null=True)),
                ("period_end", models.DateField(blank=True, null=True)),
                ("company_name", models.CharField(blank=True, default="", max_length=200)),
                ("billing_email", models.EmailField(blank=True, default="", max_length=254)),
                ("billing_address", models.TextField(blank=True, default="")),
                ("tax_ids_snapshot", models.JSONField(default=list)),
                ("notes", models.TextField(blank=True, default="")),
                ("stripe_invoice_id", models.CharField(blank=True, default="", max_length=100)),
                ("stripe_hosted_url", models.CharField(blank=True, default="", max_length=764)),
                ("paid_date", models.DateTimeField(blank=True, null=True)),
                ("created_date", models.DateTimeField(default=datetime.datetime.now)),
                ("updated_date", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "team",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="purchase_orders",
                        to="team.team",
                    ),
                ),
            ],
        ),
        migrations.AddIndex(
            model_name="teampurchaseorder",
            index=models.Index(fields=["team", "-created_date"], name="team_po_team_dt"),
        ),
    ]
