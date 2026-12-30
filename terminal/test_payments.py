"""Tests for the payment simulator.

Run only these with
    python manage.py test terminal.test_payments
"""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from .models import BillingSettings, Invoice, Payment, normalize_phone
from .test_invoices import make_call


class PhoneTests(TestCase):
    def test_accepted_forms(self):
        for text in ("0712 345 678", "0712345678", "+254712345678",
                     "254712345678", "0112-345-678", " 0712345678 "):
            self.assertRegex(normalize_phone(text), r"^254[17]\d{8}$", text)
        self.assertEqual(normalize_phone("0712345678"), "254712345678")

    def test_refused_forms(self):
        for text in ("", None, "12345", "0212345678", "07123456789",
                     "+255712345678", "abcdefghij", "0712 345 67"):
            self.assertIsNone(normalize_phone(text), text)


class PaymentFlowTests(TestCase):
    def setUp(self):
        BillingSettings.objects.create()
        self.invoice = make_call(depart=True).invoice

    def test_start_sets_amount_from_invoice_and_waits(self):
        payment = Payment.start(self.invoice, "MPESA", "0712 345 678")
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(payment.amount_kes, self.invoice.total_kes)
        self.assertEqual(payment.phone, "254712345678")
        self.assertEqual(payment.phone_masked, "2547****678")
        self.assertTrue(payment.reference.startswith(f"PCT-{self.invoice.pk}-"))
        self.assertEqual(self.invoice.payment_status, "PENDING")

    def test_success_marks_paid_with_receipt(self):
        payment = Payment.start(self.invoice, "CARD", card_brand="VISA")
        payment.complete("success")
        self.assertEqual(payment.status, Payment.Status.PAID)
        self.assertTrue(payment.receipt.startswith("SIM"))
        self.assertIsNotNone(payment.completed_at)
        invoice = Invoice.objects.get(pk=self.invoice.pk)
        self.assertEqual(invoice.payment_status, "PAID")

    def test_failed_and_cancelled_allow_a_new_attempt(self):
        for outcome, status in (("failed", "FAILED"), ("cancelled", "CANCELLED")):
            payment = Payment.start(self.invoice, "CARD", card_brand="VISA")
            payment.complete(outcome)
            self.assertEqual(payment.status, status)
            self.assertEqual(payment.receipt, "")
            self.assertTrue(payment.failure_reason)
            self.assertEqual(
                Invoice.objects.get(pk=self.invoice.pk).payment_status, "UNPAID"
            )
        Payment.start(self.invoice, "CARD", card_brand="VISA")  # a third attempt is allowed

    def test_second_waiting_payment_refused(self):
        Payment.start(self.invoice, "CARD", card_brand="VISA")
        with self.assertRaisesMessage(ValidationError, "already waiting"):
            Payment.start(self.invoice, "CARD", card_brand="VISA")
        self.assertEqual(Payment.objects.count(), 1)

    def test_paid_invoice_cannot_be_paid_again(self):
        Payment.start(self.invoice, "CARD", card_brand="VISA").complete("success")
        with self.assertRaisesMessage(ValidationError, "already paid"):
            Payment.start(self.invoice, "CARD", card_brand="VISA")

    def test_result_can_only_arrive_once(self):
        payment = Payment.start(self.invoice, "CARD", card_brand="VISA")
        payment.complete("success")
        with self.assertRaisesMessage(ValidationError, "already been completed"):
            payment.complete("failed")
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PAID)

    def test_bad_inputs(self):
        with self.assertRaises(ValidationError):
            Payment.start(self.invoice, "CASH")
        with self.assertRaisesMessage(ValidationError, "Visa or Mastercard"):
            Payment.start(self.invoice, "CARD")
        with self.assertRaisesMessage(ValidationError, "Visa or Mastercard"):
            Payment.start(self.invoice, "CARD", card_brand="AMEX")
        with self.assertRaisesMessage(ValidationError, "Kenyan mobile"):
            Payment.start(self.invoice, "MPESA", "123")
        payment = Payment.start(self.invoice, "CARD", card_brand="VISA")
        with self.assertRaises(ValidationError):
            payment.complete("maybe")
        self.assertEqual(Payment.objects.count(), 1)

    def test_nothing_to_pay_on_a_zero_invoice(self):
        BillingSettings.objects.all().update(
            berth_hire_per_metre_day_kes=0, port_dues_per_metre_kes=0,
            pilotage_towage_kes=0,
        )
        zero = make_call(depart=True).invoice
        self.assertEqual(zero.total_kes, Decimal("0.00"))
        with self.assertRaisesMessage(ValidationError, "nothing to pay"):
            Payment.start(zero, "CARD", card_brand="VISA")

    def test_database_refuses_two_paid_payments(self):
        from django.db import IntegrityError, transaction
        Payment.start(self.invoice, "CARD", card_brand="VISA").complete("success")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Payment.objects.create(
                invoice=self.invoice, reference="X1", method="CARD",
                amount_kes=1, status="PAID",
            )


class CardAndChequeTests(TestCase):
    def setUp(self):
        BillingSettings.objects.create()
        self.invoice = make_call(depart=True).invoice

    def test_card_keeps_only_the_brand(self):
        for brand in ("VISA", "MASTERCARD"):
            payment = Payment.start(self.invoice, "CARD", card_brand=brand,
                                    phone="0712345678", cheque_number="123456",
                                    bank_name="KCB")
            self.assertEqual(payment.card_brand, brand)
            self.assertEqual((payment.phone, payment.cheque_number, payment.bank_name),
                             ("", "", ""))
            payment.complete("failed")

    def test_cheque_is_recorded_and_waits_to_clear(self):
        payment = Payment.start(self.invoice, "CHEQUE", cheque_number=" 123 456 ",
                                bank_name="  KCB Bank  ")
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(payment.cheque_number, "123456")
        self.assertEqual(payment.bank_name, "KCB Bank")
        self.assertEqual(payment.amount_kes, self.invoice.total_kes)
        self.assertEqual(Invoice.objects.get(pk=self.invoice.pk).payment_status, "PENDING")

    def test_cheque_cleared_marks_paid(self):
        payment = Payment.start(self.invoice, "CHEQUE", cheque_number="123456", bank_name="KCB")
        payment.complete("success")
        self.assertEqual(payment.status, Payment.Status.PAID)
        self.assertTrue(payment.receipt)

    def test_cheque_bounce_and_withdrawal_have_their_own_reason(self):
        payment = Payment.start(self.invoice, "CHEQUE", cheque_number="123456", bank_name="KCB")
        payment.complete("failed")
        self.assertEqual(payment.failure_reason, "The cheque bounced (simulated).")
        payment = Payment.start(self.invoice, "CHEQUE", cheque_number="123457", bank_name="KCB")
        payment.complete("cancelled")
        self.assertIn("withdrawn", payment.failure_reason)
        Payment.start(self.invoice, "CHEQUE", cheque_number="123458", bank_name="KCB")  # new attempt allowed

    def test_cheque_details_are_checked(self):
        for number in ("", "12", "abcdef", "1234567890123", "12-34-56"):
            with self.assertRaisesMessage(ValidationError, "cheque number"):
                Payment.start(self.invoice, "CHEQUE", cheque_number=number, bank_name="KCB")
        for bank in ("", " ", "K", "x" * 61):
            with self.assertRaisesMessage(ValidationError, "name of the bank"):
                Payment.start(self.invoice, "CHEQUE", cheque_number="123456", bank_name=bank)
        self.assertEqual(Payment.objects.count(), 0)

    def test_second_cheque_while_one_waits_is_refused(self):
        Payment.start(self.invoice, "CHEQUE", cheque_number="123456", bank_name="KCB")
        with self.assertRaisesMessage(ValidationError, "already waiting"):
            Payment.start(self.invoice, "CARD", card_brand="VISA")


class PaymentApiTests(TestCase):
    def setUp(self):
        BillingSettings.objects.create()
        self.invoice = make_call(depart=True).invoice
        self.user = get_user_model().objects.create_user("clerk", password="pw-12345-x")
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.pay_url = f"/api/invoices/{self.invoice.pk}/pay/"

    def test_login_required(self):
        anon = APIClient()
        self.assertEqual(anon.post(self.pay_url, {"method": "CARD"}).status_code, 401)
        self.assertEqual(anon.get("/api/payments/").status_code, 401)

    def test_pay_creates_pending_payment_and_shows_on_invoice(self):
        response = self.client.post(
            self.pay_url, {"method": "MPESA", "phone": "0712345678"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["payment_status"], "PENDING")
        self.assertEqual(len(body["payments"]), 1)
        payment = body["payments"][0]
        self.assertEqual(payment["phone"], "2547****678")
        self.assertNotIn("254712345678", str(body))  # the full number is never sent
        self.assertEqual(payment["amount_kes"], str(self.invoice.total_kes))

    def test_browser_cannot_choose_the_amount(self):
        response = self.client.post(
            self.pay_url, {"method": "CARD", "card_brand": "VISA", "amount_kes": "1.00"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        payment = Payment.objects.get()
        self.assertEqual(payment.amount_kes, self.invoice.total_kes)

    def test_bad_requests_are_400_with_a_message(self):
        r = self.client.post(self.pay_url, {"method": "CASH"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.client.post(self.pay_url, {"method": "MPESA", "phone": "1"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Kenyan mobile", str(r.json()))
        r = self.client.post(self.pay_url, {}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Payment.objects.count(), 0)

    def test_card_and_cheque_through_the_api(self):
        bad = self.client.post(self.pay_url, {"method": "CARD"}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.assertIn("Visa or Mastercard", str(bad.json()))
        bad = self.client.post(self.pay_url, {"method": "CARD", "card_brand": "DISCOVER"}, format="json")
        self.assertEqual(bad.status_code, 400)
        bad = self.client.post(self.pay_url, {"method": "CHEQUE", "cheque_number": "12"}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(Payment.objects.count(), 0)
        ok = self.client.post(
            self.pay_url,
            {"method": "CHEQUE", "cheque_number": "123456", "bank_name": "KCB Bank"},
            format="json",
        )
        self.assertEqual(ok.status_code, 201)
        payment = ok.json()["payments"][0]
        self.assertEqual(payment["method"], "CHEQUE")
        self.assertEqual(payment["cheque_number"], "123456")
        self.assertEqual(payment["bank_name"], "KCB Bank")
        self.assertEqual(ok.json()["payment_status"], "PENDING")

    def test_second_click_is_refused(self):
        self.client.post(self.pay_url, {"method": "CARD", "card_brand": "VISA"}, format="json")
        again = self.client.post(self.pay_url, {"method": "CARD", "card_brand": "VISA"}, format="json")
        self.assertEqual(again.status_code, 400)
        self.assertIn("already waiting", str(again.json()))

    def test_unknown_invoice_404(self):
        self.assertEqual(
            self.client.post("/api/invoices/99999/pay/", {"method": "CARD"}, format="json").status_code, 404
        )

    def test_simulate_success_then_invoice_is_paid(self):
        self.client.post(self.pay_url, {"method": "CARD", "card_brand": "VISA"}, format="json")
        payment = Payment.objects.get()
        r = self.client.post(f"/api/payments/{payment.pk}/simulate/", {"outcome": "success"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "PAID")
        self.assertTrue(r.json()["receipt"].startswith("SIM"))
        invoice = self.client.get(f"/api/invoices/{self.invoice.pk}/").json()
        self.assertEqual(invoice["payment_status"], "PAID")
        # a second result is refused
        again = self.client.post(f"/api/payments/{payment.pk}/simulate/", {"outcome": "failed"}, format="json")
        self.assertEqual(again.status_code, 400)

    def test_simulate_bad_outcome(self):
        self.client.post(self.pay_url, {"method": "CARD", "card_brand": "VISA"}, format="json")
        payment = Payment.objects.get()
        r = self.client.post(f"/api/payments/{payment.pk}/simulate/", {"outcome": "maybe"}, format="json")
        self.assertEqual(r.status_code, 400)

    @override_settings(PAYMENT_SIMULATOR=False)
    def test_simulator_can_be_switched_off(self):
        self.client.post(self.pay_url, {"method": "CARD", "card_brand": "VISA"}, format="json")
        payment = Payment.objects.get()
        r = self.client.post(f"/api/payments/{payment.pk}/simulate/", {"outcome": "success"}, format="json")
        self.assertEqual(r.status_code, 404)
        payment.refresh_from_db()
        self.assertEqual(payment.status, "PENDING")

    def test_payments_are_read_only_through_the_api(self):
        self.client.post(self.pay_url, {"method": "CARD", "card_brand": "VISA"}, format="json")
        payment = Payment.objects.get()
        self.assertEqual(self.client.post("/api/payments/", {}, format="json").status_code, 405)
        self.assertEqual(
            self.client.patch(f"/api/payments/{payment.pk}/", {"status": "PAID"}, format="json").status_code, 405
        )
        self.assertEqual(self.client.delete(f"/api/payments/{payment.pk}/").status_code, 405)
        listing = self.client.get("/api/payments/").json()
        listing = listing["results"] if isinstance(listing, dict) else listing
        self.assertEqual(len(listing), 1)
        self.assertEqual(listing[0]["status"], "PENDING")

    def test_unpaid_invoice_shows_unpaid(self):
        body = self.client.get(f"/api/invoices/{self.invoice.pk}/").json()
        self.assertEqual(body["payment_status"], "UNPAID")
        self.assertEqual(body["payments"], []) 