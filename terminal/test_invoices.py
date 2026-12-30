"""Tests for charges, invoices and the tax calculation.

Run only these with
    python manage.py test terminal.test_invoices
"""

from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import (
    BillingSettings,
    Berth,
    Container,
    Invoice,
    Tariff,
    Vessel,
    VesselCall,
    money,
)


def make_call(length="200.0", days=3, depart=False, berth=None):
    """A vessel that arrived `days` days ago (and optionally has left now)."""
    vessel = Vessel.objects.create(
        imo_number=f"9{VesselCall.objects.count() + Vessel.objects.count():06d}",
        name="MV Test",
        length_m=Decimal(length),
        draft_m=Decimal("10.0"),
    )
    now = timezone.now()
    call = VesselCall.objects.create(
        vessel=vessel,
        berth=berth,
        eta=now - timedelta(days=days, hours=1),
        etd=now + timedelta(days=1),
        ata=now - timedelta(days=days),
    )
    if depart:
        call.record_departure()
    return call


class MoneyTests(TestCase):
    def test_rounds_half_up(self):
        self.assertEqual(money(Decimal("2.675")), Decimal("2.68"))
        self.assertEqual(money(Decimal("2.674")), Decimal("2.67"))


class SettingsTests(TestCase):
    def test_load_makes_one_row_with_defaults(self):
        first = BillingSettings.load()
        second = BillingSettings.load()
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(BillingSettings.objects.count(), 1)
        self.assertEqual(first.tax_name, "VAT")


class InvoiceCalculationTests(TestCase):
    def setUp(self):
        BillingSettings.objects.create(
            berth_hire_per_metre_day_kes=Decimal("40"),
            port_dues_per_metre_kes=Decimal("120"),
            pilotage_towage_kes=Decimal("85000"),
            tax_name="VAT",
            tax_rate_percent=Decimal("16"),
        )

    def test_no_invoice_before_departure(self):
        call = make_call()
        self.assertFalse(Invoice.objects.exists())
        self.assertIsNone(Invoice.create_for_call(call))

    def test_departure_makes_invoice_with_right_amounts(self):
        call = make_call(length="200.0", days=3, depart=True)
        invoice = call.invoice
        # Arrived exactly 3 days ago, so 3 days alongside (a few seconds more
        # would count a 4th day, so the test uses its own clock reading).
        days = [l for l in invoice.lines.all() if l.unit == "day"][0].quantity
        self.assertIn(days, (Decimal("3"), Decimal("4")))
        berth = Decimal("8000.00") * days
        self.assertEqual(invoice.subtotal_kes, berth + Decimal("24000.00") + Decimal("85000.00"))
        self.assertEqual(invoice.tax_kes, money(invoice.subtotal_kes * Decimal("0.16")))
        self.assertEqual(invoice.total_kes, invoice.subtotal_kes + invoice.tax_kes)
        self.assertEqual(invoice.lines.count(), 3)
        self.assertEqual(invoice.number, f"INV-{invoice.pk:06d}")

    def test_part_of_a_day_counts_as_a_day_and_minimum_one(self):
        call = make_call(days=0)
        call.ata = timezone.now() - timedelta(minutes=5)
        call.save()
        call.record_departure()
        line = call.invoice.lines.get(unit="day")
        self.assertEqual(line.quantity, Decimal("1"))

    def test_only_one_invoice_even_if_saved_again(self):
        call = make_call(depart=True)
        call.save()
        call.save()
        self.assertEqual(Invoice.objects.count(), 1)
        self.assertEqual(Invoice.create_for_call(call).pk, call.invoice.pk)

    def test_departure_recorded_in_admin_style_also_invoices(self):
        call = make_call()
        call.atd = timezone.now()
        call.save()  # not through record_departure()
        self.assertTrue(Invoice.objects.filter(vessel_call=call).exists())

    def test_later_price_change_does_not_touch_old_invoice(self):
        first = make_call(depart=True).invoice
        old_total = first.total_kes
        old_lines = list(first.lines.values_list("unit_price_kes", flat=True))

        settings = BillingSettings.load()
        settings.tax_rate_percent = Decimal("10")
        settings.pilotage_towage_kes = Decimal("1")
        settings.save()

        first.refresh_from_db()
        self.assertEqual(first.total_kes, old_total)
        self.assertEqual(first.tax_rate_percent, Decimal("16.00"))
        self.assertEqual(
            list(first.lines.values_list("unit_price_kes", flat=True)), old_lines
        )
        second = make_call(depart=True).invoice
        self.assertEqual(second.tax_rate_percent, Decimal("10.00"))
        self.assertEqual(
            second.lines.get(description="Pilotage and towage").amount_kes,
            Decimal("1.00"),
        )

    def test_price_of_zero_leaves_the_line_out(self):
        settings = BillingSettings.load()
        settings.pilotage_towage_kes = Decimal("0")
        settings.save()
        invoice = make_call(depart=True).invoice
        names = [l.description for l in invoice.lines.all()]
        self.assertNotIn("Pilotage and towage", names)
        self.assertEqual(len(names), 2)

    def test_zero_tax(self):
        settings = BillingSettings.load()
        settings.tax_rate_percent = Decimal("0")
        settings.save()
        invoice = make_call(depart=True).invoice
        self.assertEqual(invoice.tax_kes, Decimal("0.00"))
        self.assertEqual(invoice.total_kes, invoice.subtotal_kes)

    def test_tax_rounds_to_cents(self):
        settings = BillingSettings.load()
        settings.berth_hire_per_metre_day_kes = Decimal("0")
        settings.port_dues_per_metre_kes = Decimal("0")
        settings.pilotage_towage_kes = Decimal("0.05")
        settings.save()
        invoice = make_call(depart=True).invoice
        self.assertEqual(invoice.subtotal_kes, Decimal("0.05"))
        self.assertEqual(invoice.tax_kes, Decimal("0.01"))  # 0.008 rounds up
        self.assertEqual(invoice.total_kes, Decimal("0.06"))

    def test_lines_add_up_to_subtotal(self):
        invoice = make_call(depart=True).invoice
        self.assertEqual(
            sum(l.amount_kes for l in invoice.lines.all()), invoice.subtotal_kes
        )


class StorageOnInvoiceTests(TestCase):
    def setUp(self):
        BillingSettings.objects.create(
            berth_hire_per_metre_day_kes=Decimal("0"),
            port_dues_per_metre_kes=Decimal("0"),
            pilotage_towage_kes=Decimal("0"),
            tax_rate_percent=Decimal("16"),
        )
        Tariff.objects.create(size_ft=20, free_days=3, daily_rate_kes=Decimal("500"))
        Tariff.objects.create(size_ft=40, free_days=3, daily_rate_kes=Decimal("900"))

    def test_storage_counts_only_up_to_departure(self):
        call = make_call(days=6)
        # In the yard from the arrival; vessel leaves 6 days later.
        Container.objects.create(
            number="MSKU0000001", size_ft=20, vessel_call=call,
            status=Container.Status.IN_YARD, arrived_at=call.ata,
        )
        Container.objects.create(
            number="MSKU0000002", size_ft=40, vessel_call=call,
            status=Container.Status.IN_YARD, arrived_at=call.ata,
        )
        call.record_departure()
        invoice = call.invoice
        twenty = invoice.lines.get(description__contains="20ft")
        forty = invoice.lines.get(description__contains="40ft")
        # about 6 days stored, 3 free: 3 chargeable (or 4 if a few seconds tipped over)
        self.assertIn(twenty.quantity, (Decimal("3"), Decimal("4")))
        self.assertEqual(twenty.unit_price_kes, Decimal("500.00"))
        self.assertEqual(forty.unit_price_kes, Decimal("900.00"))
        self.assertEqual(invoice.lines.count(), 2)

    def test_storage_charge_stops_at_as_of(self):
        call = make_call(days=10)
        box = Container.objects.create(
            number="MSKU0000003", size_ft=20, vessel_call=call,
            status=Container.Status.IN_YARD, arrived_at=call.ata,
        )
        later = box.storage_charge()
        capped = box.storage_charge(as_of=call.ata + timedelta(days=5))
        self.assertIn(later["days_stored"], (10, 11))  # seconds can tip a day over
        self.assertEqual(capped["days_stored"], 5)
        self.assertEqual(capped["chargeable_days"], 2)

    def test_boxes_within_free_days_add_no_line(self):
        call = make_call(days=2)
        Container.objects.create(
            number="MSKU0000004", size_ft=20, vessel_call=call,
            status=Container.Status.IN_YARD, arrived_at=call.ata,
        )
        call.record_departure()
        self.assertEqual(call.invoice.lines.count(), 0)
        self.assertEqual(call.invoice.total_kes, Decimal("0.00"))


class InvoiceApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = get_user_model().objects.create_user("clerk", password="pw-12345-x")
        berth = Berth.objects.create(
            name="Berth 16", length_m=Decimal("250"), max_draft_m=Decimal("12")
        )
        self.call = make_call(depart=True, berth=berth)
        self.invoice = self.call.invoice

    def test_login_required(self):
        self.assertEqual(self.client.get("/api/invoices/").status_code, 401)
        self.assertEqual(
            self.client.get(f"/api/invoices/{self.invoice.pk}/").status_code, 401
        )

    def test_list_and_detail(self):
        self.client.force_authenticate(self.user)
        listing = self.client.get("/api/invoices/")
        self.assertEqual(listing.status_code, 200)
        rows = listing.json()
        rows = rows["results"] if isinstance(rows, dict) else rows
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["number"], self.invoice.number)
        self.assertEqual(row["vessel_name"], "MV Test")
        self.assertEqual(row["berth_name"], "Berth 16")
        self.assertEqual(row["tax_name"], "VAT")
        self.assertEqual(len(row["lines"]), 3)
        self.assertEqual(row["total_kes"], str(self.invoice.total_kes))
        detail = self.client.get(f"/api/invoices/{self.invoice.pk}/")
        self.assertEqual(detail.status_code, 200)

    def test_invoices_cannot_be_made_changed_or_deleted_through_the_api(self):
        self.client.force_authenticate(self.user)
        url = f"/api/invoices/{self.invoice.pk}/"
        self.assertEqual(self.client.post("/api/invoices/", {}).status_code, 405)
        self.assertEqual(self.client.patch(url, {"total_kes": "1"}).status_code, 405)
        self.assertEqual(self.client.delete(url).status_code, 405)
        self.invoice.refresh_from_db()
        self.assertNotEqual(self.invoice.total_kes, Decimal("1"))

    def test_depart_button_endpoint_creates_the_invoice(self):
        self.client.force_authenticate(self.user)
        call = make_call(days=1)
        response = self.client.post(f"/api/vessel-calls/{call.pk}/depart/")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Invoice.objects.filter(vessel_call=call).exists())
        # a second click is refused and makes no second invoice
        again = self.client.post(f"/api/vessel-calls/{call.pk}/depart/")
        self.assertEqual(again.status_code, 400)
        self.assertEqual(Invoice.objects.filter(vessel_call=call).count(), 1)


class MakeInvoicesCommandTests(TestCase):
    def test_makes_missing_invoices_once(self):
        call = make_call(depart=True)
        call.invoice.lines.all().delete()
        call.invoice.delete()
        out = StringIO()
        call_command("make_invoices", stdout=out)
        self.assertIn("Made 1 invoice", out.getvalue())
        out = StringIO()
        call_command("make_invoices", stdout=out)
        self.assertIn("Made 0 invoice", out.getvalue()) 