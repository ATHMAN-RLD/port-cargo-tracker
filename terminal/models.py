import re
import uuid
from decimal import ROUND_HALF_UP, Decimal
from math import ceil

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import IntegrityError, models, transaction
from django.utils import timezone

from .photos import process_photo, validate_photo, vessel_photo_path


class Vessel(models.Model):
    """A ship. Exists once, no matter how many times it visits the port."""

    imo_number = models.CharField(max_length=7, unique=True)  # permanent ID
    mmsi = models.CharField(max_length=9, blank=True)  # used by AIS feeds
    name = models.CharField(max_length=100)
    flag = models.CharField(max_length=60, blank=True)
    length_m = models.DecimalField(max_digits=6, decimal_places=1)
    draft_m = models.DecimalField(max_digits=4, decimal_places=1)
    # Our own photo of the ship (uploaded by us, never copied from a website).
    # Optional. The rules and the clean-up are in photos.py.
    photo = models.ImageField(
        upload_to=vessel_photo_path,
        blank=True,
        validators=[validate_photo],
    )

    def save(self, *args, **kwargs):
        # Remember the old file, so it can be deleted if the photo changes.
        old_name = ""
        if self.pk:
            old_name = (
                Vessel.objects.filter(pk=self.pk)
                .values_list("photo", flat=True)
                .first()
                or ""
            )

        # A new upload (not yet stored) is shrunk and cleaned first.
        if self.photo and not self.photo._committed:
            self.photo = process_photo(self.photo)

        super().save(*args, **kwargs)

        # Replaced or removed: the old file is no longer needed.
        if old_name and old_name != self.photo.name:
            self.photo.storage.delete(old_name)

    def __str__(self):
        return f"{self.name} (IMO {self.imo_number})"


class Berth(models.Model):
    """A physical docking position at the quay."""

    name = models.CharField(max_length=20, unique=True)  # e.g. "Berth 16"
    length_m = models.DecimalField(max_digits=6, decimal_places=1)
    max_draft_m = models.DecimalField(max_digits=4, decimal_places=1)
    # Where the berth is on the map. Optional: a berth without a location
    # simply does not appear on the map page yet.
    latitude = models.FloatField(
        null=True,
        blank=True,
        validators=[MinValueValidator(-90), MaxValueValidator(90)],
        help_text="Decimal degrees, south is negative. Mombasa is about -4.06.",
    )
    longitude = models.FloatField(
        null=True,
        blank=True,
        validators=[MinValueValidator(-180), MaxValueValidator(180)],
        help_text="Decimal degrees, west is negative. Mombasa is about 39.66.",
    )

    def clean(self):
        # A point needs both numbers. One without the other cannot be drawn.
        if (self.latitude is None) != (self.longitude is None):
            raise ValidationError("Give both latitude and longitude, or neither.")

    def __str__(self):
        return self.name


class VesselCall(models.Model):
    """One visit of a vessel to the port: the heart of berth planning."""

    class Status(models.TextChoices):
        EXPECTED = "EXPECTED", "Expected"
        ALONGSIDE = "ALONGSIDE", "Alongside"
        DEPARTED = "DEPARTED", "Departed"

    vessel = models.ForeignKey(Vessel, on_delete=models.PROTECT, related_name="calls")
    berth = models.ForeignKey(
        Berth, null=True, blank=True, on_delete=models.PROTECT, related_name="calls"
    )
    eta = models.DateTimeField()  # estimated arrival
    etd = models.DateTimeField()  # estimated departure
    ata = models.DateTimeField(null=True, blank=True)  # actual arrival
    atd = models.DateTimeField(null=True, blank=True)  # actual departure
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.EXPECTED
    )

    class Meta:
        # Enforced by the database itself, even if clean() is skipped.
        # The berth-overlap guard is PostgreSQL-only, so it lives in
        # migration 0004 rather than here.
        constraints = [
            models.CheckConstraint(
                condition=models.Q(etd__gt=models.F("eta")),
                name="vesselcall_departure_after_arrival",
            ),
        ]

    def clean(self):
        # Guards: if a field failed form validation it is None here, and
        # comparing None with a date would crash instead of showing a message.
        if self.eta and self.etd and self.etd <= self.eta:
            raise ValidationError("Departure must be after arrival.")

        # Actual times describe things that already happened.
        now = timezone.now()
        if self.ata and self.ata > now:
            raise ValidationError("Actual arrival cannot be in the future.")
        if self.atd:
            if not self.ata:
                raise ValidationError(
                    "Actual departure needs an actual arrival first."
                )
            if self.atd <= self.ata:
                raise ValidationError(
                    "Actual departure must be after actual arrival."
                )
            if self.atd > now:
                raise ValidationError("Actual departure cannot be in the future.")

        if self.berth_id and self.eta and self.etd:
            clash = VesselCall.objects.filter(
                berth=self.berth, eta__lt=self.etd, etd__gt=self.eta
            ).exclude(pk=self.pk)
            if clash.exists():
                raise ValidationError("This berth is already booked in that window.")

    def save(self, *args, **kwargs):
        # The status is never typed in by hand: it follows from the actual
        # times, so the two can never disagree.
        #   departure recorded -> Departed
        #   arrival recorded   -> Alongside
        #   neither            -> Expected
        if self.atd:
            self.status = self.Status.DEPARTED
        elif self.ata:
            self.status = self.Status.ALONGSIDE
        else:
            self.status = self.Status.EXPECTED
        super().save(*args, **kwargs)
        # A departed vessel is invoiced, once. Whatever way the departure was
        # recorded (button, API or admin), the invoice follows from it.
        if self.atd:
            Invoice.create_for_call(self)

    def record_arrival(self):
        """The vessel is alongside now. Uses the server's clock."""
        if self.ata:
            raise ValidationError("This vessel has already arrived.")
        self.ata = timezone.now()
        self.clean()
        self.save()

    def record_departure(self):
        """The vessel has left the berth now. Uses the server's clock."""
        if not self.ata:
            raise ValidationError("This vessel has not arrived yet.")
        if self.atd:
            raise ValidationError("This vessel has already departed.")
        self.atd = timezone.now()
        self.clean()
        self.save()

    def __str__(self):
        return f"{self.vessel.name} arriving {self.eta:%Y-%m-%d}"


class YardSlot(models.Model):
    """One stacking position in the container yard."""

    block = models.CharField(max_length=5)  # e.g. "A"
    bay = models.PositiveSmallIntegerField()
    row = models.PositiveSmallIntegerField()
    tier = models.PositiveSmallIntegerField()  # stack height, 1 = ground

    class Meta:
        unique_together = ("block", "bay", "row", "tier")

    def __str__(self):
        return f"{self.block}-{self.bay}-{self.row}-{self.tier}"


class Container(models.Model):
    """A container (the box), identified by its ISO 6346 number."""

    class Status(models.TextChoices):
        ON_VESSEL = "ON_VESSEL", "On vessel"
        IN_YARD = "IN_YARD", "In yard"
        GATED_OUT = "GATED_OUT", "Gated out"

    number = models.CharField(max_length=11, unique=True)  # e.g. MSKU1234567
    size_ft = models.PositiveSmallIntegerField(choices=[(20, "20ft"), (40, "40ft")])
    weight_kg = models.PositiveIntegerField(null=True, blank=True)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.ON_VESSEL
    )
    vessel_call = models.ForeignKey(
        VesselCall, on_delete=models.PROTECT, related_name="containers"
    )
    # OneToOne = a slot can hold at most one container at a time
    slot = models.OneToOneField(
        YardSlot, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="container",
    )
    # When the box entered the yard: the start of the storage clock
    arrived_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.number

    def storage_charge(self, as_of=None):
        """Work out storage days and the fee owed.

        Clock starts at arrived_at. It stops at the gate-out time, or at
        "now" if the box is still in the yard (a running charge).
        Any part of a day counts as a full day.
        as_of: count only up to this moment (an invoice uses the vessel's
        departure time), instead of up to now.
        Returns None if arrived_at or a matching Tariff is missing.
        """
        if self.arrived_at is None:
            return None
        tariff = Tariff.objects.filter(size_ft=self.size_ft).first()
        if tariff is None:
            return None

        gate_out = (
            self.gate_events.filter(direction=GateEvent.Direction.OUT)
            .order_by("-timestamp")
            .first()
        )
        end = gate_out.timestamp if gate_out else timezone.now()
        if as_of is not None and as_of < end:
            end = as_of

        seconds = (end - self.arrived_at).total_seconds()
        days_stored = max(0, ceil(seconds / 86400))
        chargeable_days = max(0, days_stored - tariff.free_days)
        return {
            "days_stored": days_stored,
            "free_days": tariff.free_days,
            "chargeable_days": chargeable_days,
            "amount_kes": chargeable_days * tariff.daily_rate_kes,
            "still_in_yard": gate_out is None,
        }


class GateEvent(models.Model):
    """A truck passing the gate. Many events per container over its life."""

    class Direction(models.TextChoices):
        IN = "IN", "Gate in"
        OUT = "OUT", "Gate out"

    container = models.ForeignKey(
        Container, on_delete=models.PROTECT, related_name="gate_events"
    )
    direction = models.CharField(max_length=3, choices=Direction.choices)
    truck_plate = models.CharField(max_length=15)
    appointment_ref = models.CharField(max_length=30, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    def clean(self):
        # Only check brand-new events, so old records can still be edited.
        if self.pk is None and self.container_id:
            if (
                self.direction == self.Direction.OUT
                and self.container.status != Container.Status.IN_YARD
            ):
                raise ValidationError(
                    "Only a container that is in the yard can gate out."
                )

    def save(self, *args, **kwargs):
        is_new = self.pk is None
        # atomic = both changes succeed together, or neither is saved
        with transaction.atomic():
            super().save(*args, **kwargs)
            if is_new and self.direction == self.Direction.OUT:
                container = self.container
                container.status = Container.Status.GATED_OUT
                container.slot = None  # frees the yard slot
                container.save()

    def __str__(self):
        return f"{self.container.number} {self.direction} {self.timestamp:%Y-%m-%d %H:%M}"


class Tariff(models.Model):
    """Storage pricing per container size. Editable in admin, not in code."""

    size_ft = models.PositiveSmallIntegerField(
        choices=[(20, "20ft"), (40, "40ft")], unique=True
    )
    free_days = models.PositiveSmallIntegerField(default=3)
    daily_rate_kes = models.DecimalField(max_digits=8, decimal_places=2)

    def __str__(self):
        return f"{self.size_ft}ft: {self.free_days} free days, KES {self.daily_rate_kes}/day"


MONEY = Decimal("0.01")


def money(value):
    """Round to whole cents, half up (what people expect from a calculator)."""
    return Decimal(value).quantize(MONEY, rounding=ROUND_HALF_UP)


class BillingSettings(models.Model):
    """The prices and the tax rate used for invoices. One row, edited in admin.

    Changing a price here changes FUTURE invoices only: every invoice keeps
    its own copy of the prices and the tax rate it was made with.
    """

    berth_hire_per_metre_day_kes = models.DecimalField(
        max_digits=8, decimal_places=2, default=Decimal("40.00"),
        help_text="Berth hire: KES per metre of vessel length, per day alongside "
        "(part of a day counts as a full day).",
    )
    port_dues_per_metre_kes = models.DecimalField(
        max_digits=8, decimal_places=2, default=Decimal("120.00"),
        help_text="Port dues: KES per metre of vessel length, once per visit.",
    )
    pilotage_towage_kes = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("85000.00"),
        help_text="Pilotage and towage: one fixed fee per visit.",
    )
    tax_name = models.CharField(max_length=30, default="VAT")
    tax_rate_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("16.00"),
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text="Check the correct rate and which services it applies to "
        "with KRA or an accountant. These are demo values.",
    )

    class Meta:
        verbose_name = "billing settings"
        verbose_name_plural = "billing settings"

    @classmethod
    def load(cls):
        """The one settings row (made with the default demo values if missing)."""
        row = cls.objects.order_by("pk").first()
        return row or cls.objects.create()

    def __str__(self):
        return "Billing settings"


class Invoice(models.Model):
    """The bill for one vessel visit, made when the vessel departs.

    DEMO ONLY: this is a calculation exercise, not a tax invoice. A real
    invoice in Kenya must be issued through KRA's eTIMS.
    """

    vessel_call = models.OneToOneField(
        VesselCall, on_delete=models.PROTECT, related_name="invoice"
    )
    issued_at = models.DateTimeField(auto_now_add=True)
    # Copies of the tax settings at the moment of issue.
    tax_name = models.CharField(max_length=30)
    tax_rate_percent = models.DecimalField(max_digits=5, decimal_places=2)
    subtotal_kes = models.DecimalField(max_digits=12, decimal_places=2)
    tax_kes = models.DecimalField(max_digits=12, decimal_places=2)
    total_kes = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ["-issued_at", "-id"]

    @property
    def number(self):
        return f"INV-{self.pk:06d}"

    @property
    def payment_status(self):
        """PAID, PENDING (a payment is waiting for its result) or UNPAID.

        Worked out from the payments (never typed in by hand), so it can
        never disagree with them. Uses .all() so a prefetch is honoured.
        """
        states = {payment.status for payment in self.payments.all()}
        if Payment.Status.PAID in states:
            return "PAID"
        if Payment.Status.PENDING in states:
            return "PENDING"
        return "UNPAID"

    def __str__(self):
        return f"{self.number} ({self.vessel_call})"

    @classmethod
    def create_for_call(cls, call):
        """Make the invoice for a departed call. Does nothing if it exists."""
        if not call.atd or not call.ata:
            return None
        with transaction.atomic():
            existing = cls.objects.filter(vessel_call=call).first()
            if existing:
                return existing

            settings = BillingSettings.load()
            vessel = call.vessel
            length = vessel.length_m
            lines = []

            # Berth hire: days alongside (part of a day = a full day, at least 1).
            days = max(1, ceil((call.atd - call.ata).total_seconds() / 86400))
            lines.append(
                (f"Berth hire ({length} m vessel)", Decimal(days), "day",
                 money(length * settings.berth_hire_per_metre_day_kes))
            )
            # Port dues: once per visit, by length.
            lines.append(
                (f"Port dues ({length} m vessel)", Decimal(1), "visit",
                 money(length * settings.port_dues_per_metre_kes))
            )
            # Pilotage and towage: one fixed fee.
            lines.append(
                ("Pilotage and towage", Decimal(1), "visit",
                 money(settings.pilotage_towage_kes))
            )
            # Container storage: chargeable days of the boxes of this visit,
            # counted up to the moment the vessel departed.
            for size in (20, 40):
                tariff = Tariff.objects.filter(size_ft=size).first()
                if tariff is None:
                    continue
                chargeable = 0
                for box in call.containers.filter(size_ft=size):
                    charge = box.storage_charge(as_of=call.atd)
                    if charge:
                        chargeable += charge["chargeable_days"]
                if chargeable:
                    lines.append(
                        (f"Container storage, {size}ft (container-days after "
                         f"free days)", Decimal(chargeable), "container-day",
                         money(tariff.daily_rate_kes))
                    )

            # Drop lines priced at zero (a price left at 0 means "not charged").
            lines = [row for row in lines if row[3] > 0]
            subtotal = sum((money(qty * price) for _, qty, _, price in lines),
                           Decimal("0.00"))
            tax = money(subtotal * settings.tax_rate_percent / Decimal(100))

            invoice = cls.objects.create(
                vessel_call=call,
                tax_name=settings.tax_name,
                tax_rate_percent=settings.tax_rate_percent,
                subtotal_kes=subtotal,
                tax_kes=tax,
                total_kes=subtotal + tax,
            )
            for description, qty, unit, price in lines:
                InvoiceLine.objects.create(
                    invoice=invoice,
                    description=description,
                    quantity=qty,
                    unit=unit,
                    unit_price_kes=price,
                    amount_kes=money(qty * price),
                )
            return invoice


class InvoiceLine(models.Model):
    """One row of an invoice: what, how many, at what price."""

    invoice = models.ForeignKey(
        Invoice, on_delete=models.CASCADE, related_name="lines"
    )
    description = models.CharField(max_length=120)
    quantity = models.DecimalField(max_digits=8, decimal_places=2)
    unit = models.CharField(max_length=20)
    unit_price_kes = models.DecimalField(max_digits=10, decimal_places=2)
    amount_kes = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.description}: {self.amount_kes}"


def normalize_phone(text):
    """A Kenyan mobile number as 2547XXXXXXXX, or None if it is not one.

    Accepts 0712 345 678, 0112345678, +254712345678 and 254712345678.
    """
    digits = re.sub(r"[\s\-]", "", text or "")
    if digits.startswith("+"):
        digits = digits[1:]
    if digits.startswith("0"):
        digits = "254" + digits[1:]
    return digits if re.fullmatch(r"254[17]\d{8}", digits) else None


class Payment(models.Model):
    """One attempt to pay an invoice. SIMULATED: no real money moves.

    The flow copies how a real payment provider (such as Pesapal) works, so
    the simulator can be replaced later without changing the pages:
      1. start()    : we create the payment as PENDING, amount set by us.
      2. the customer pays (or does not) on the provider's side.
      3. complete() : the provider's callback tells us the result, and only
                      then does the payment become PAID, FAILED or CANCELLED.
    The amount always comes from the invoice, never from the browser.
    """

    class Method(models.TextChoices):
        MPESA = "MPESA", "M-Pesa"
        CARD = "CARD", "Card"
        CHEQUE = "CHEQUE", "Cheque"

    class CardBrand(models.TextChoices):
        VISA = "VISA", "Visa"
        MASTERCARD = "MASTERCARD", "Mastercard"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Waiting for payment"
        PAID = "PAID", "Paid"
        FAILED = "FAILED", "Failed"
        CANCELLED = "CANCELLED", "Cancelled"

    invoice = models.ForeignKey(
        Invoice, on_delete=models.PROTECT, related_name="payments"
    )
    reference = models.CharField(max_length=40, unique=True)  # our own, sent to the provider
    method = models.CharField(max_length=10, choices=Method.choices)
    phone = models.CharField(max_length=12, blank=True)  # M-Pesa only
    # Card: only the kind of card. NO card number is ever asked for or stored.
    card_brand = models.CharField(
        max_length=12, choices=CardBrand.choices, blank=True
    )
    # Cheque: written down by the clerk who received it. It stays PENDING
    # until the bank clears it (or it bounces).
    cheque_number = models.CharField(max_length=12, blank=True)
    bank_name = models.CharField(max_length=60, blank=True)
    amount_kes = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING
    )
    receipt = models.CharField(max_length=20, blank=True)  # set when paid
    failure_reason = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            # The database itself refuses a second paid payment, or a second
            # waiting payment, for the same invoice (two clicks at once).
            models.UniqueConstraint(
                fields=["invoice"],
                condition=models.Q(status="PAID"),
                name="one_paid_payment_per_invoice",
            ),
            models.UniqueConstraint(
                fields=["invoice"],
                condition=models.Q(status="PENDING"),
                name="one_pending_payment_per_invoice",
            ),
        ]

    def __str__(self):
        return f"{self.reference} {self.status}"

    @property
    def phone_masked(self):
        """2547****678: enough to recognise, not enough to copy."""
        return f"{self.phone[:4]}****{self.phone[-3:]}" if self.phone else ""

    @classmethod
    def start(cls, invoice, method, phone="", card_brand="",
              cheque_number="", bank_name=""):
        """Begin paying `invoice`. Raises ValidationError with a clear message.

        Only the details that belong to the chosen method are kept.
        """
        if method not in cls.Method.values:
            raise ValidationError("Choose M-Pesa, Card or Cheque.")
        normalized = ""
        brand = ""
        number = ""
        bank = ""
        if method == cls.Method.MPESA:
            normalized = normalize_phone(phone)
            if normalized is None:
                raise ValidationError(
                    "Enter a Kenyan mobile number, like 0712 345 678."
                )
        elif method == cls.Method.CARD:
            if card_brand not in cls.CardBrand.values:
                raise ValidationError("Choose Visa or Mastercard.")
            brand = card_brand
        else:  # cheque
            number = re.sub(r"\s", "", cheque_number or "")
            if not re.fullmatch(r"\d{4,12}", number):
                raise ValidationError(
                    "Enter the cheque number (digits only, 4 to 12 of them)."
                )
            bank = (bank_name or "").strip()
            if not 2 <= len(bank) <= 60:
                raise ValidationError("Enter the name of the bank on the cheque.")
        with transaction.atomic():
            # Lock the invoice so two clicks cannot both start a payment.
            invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
            if invoice.total_kes <= 0:
                raise ValidationError("This invoice has nothing to pay.")
            status = invoice.payment_status
            if status == "PAID":
                raise ValidationError("This invoice is already paid.")
            if status == "PENDING":
                raise ValidationError(
                    "A payment for this invoice is already waiting for its result."
                )
            try:
                return cls.objects.create(
                    invoice=invoice,
                    reference=f"PCT-{invoice.pk}-{uuid.uuid4().hex[:8].upper()}",
                    method=method,
                    phone=normalized,
                    card_brand=brand,
                    cheque_number=number,
                    bank_name=bank,
                    amount_kes=invoice.total_kes,  # decided here, on the server
                )
            except IntegrityError:
                raise ValidationError(
                    "A payment for this invoice is already in progress."
                )

    def complete(self, outcome):
        """The provider's answer: 'success', 'failed' or 'cancelled'.

        Only a waiting payment can be completed, and only once.
        """
        cheque = self.method == self.Method.CHEQUE
        outcomes = {
            "success": (self.Status.PAID, ""),
            "failed": (
                self.Status.FAILED,
                "The cheque bounced (simulated)." if cheque
                else "The payment failed (simulated).",
            ),
            "cancelled": (
                self.Status.CANCELLED,
                "The cheque was withdrawn (simulated)." if cheque
                else "The customer cancelled (simulated).",
            ),
        }
        if outcome not in outcomes:
            raise ValidationError("The outcome must be success, failed or cancelled.")
        with transaction.atomic():
            fresh = Payment.objects.select_for_update().get(pk=self.pk)
            if fresh.status != self.Status.PENDING:
                raise ValidationError("This payment has already been completed.")
            status, reason = outcomes[outcome]
            fresh.status = status
            fresh.failure_reason = reason
            fresh.completed_at = timezone.now()
            if status == self.Status.PAID:
                fresh.receipt = "SIM" + uuid.uuid4().hex[:10].upper()
            fresh.save()
        self.refresh_from_db()
        return self 