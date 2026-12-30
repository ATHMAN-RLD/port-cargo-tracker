import copy

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from rest_framework import serializers

from .models import (
    Berth,
    Container,
    GateEvent,
    Invoice,
    InvoiceLine,
    Payment,
    Tariff,
    Vessel,
    VesselCall,
    YardSlot,
)
from .photos import validate_photo


class CleanedModelSerializer(serializers.ModelSerializer):
    """Runs the model's clean() rules before saving.

    Django's admin calls clean() automatically, but the API does not.
    This makes the API enforce the same rules (berth clashes, gate-out
    checks), so there is only one set of business rules.
    """

    def validate(self, attrs):
        model = self.Meta.model
        if self.instance is not None:
            candidate = copy.copy(self.instance)
            for name, value in attrs.items():
                setattr(candidate, name, value)
        else:
            candidate = model(**attrs)
        try:
            candidate.clean()
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)
        return attrs


class VesselSerializer(serializers.ModelSerializer):
    # The photo is sent as a web address the browser can show, or null.
    # (Uploading goes through VesselPhotoSerializer below, not through here.)
    photo_url = serializers.SerializerMethodField()

    class Meta:
        model = Vessel
        fields = [
            "id",
            "imo_number",
            "mmsi",
            "name",
            "flag",
            "length_m",
            "draft_m",
            "photo_url",
        ]

    def get_photo_url(self, obj):
        return obj.photo.url if obj.photo else None


class VesselPhotoSerializer(serializers.Serializer):
    """The upload: one picture, checked by the same rules as the admin."""

    photo = serializers.ImageField(validators=[validate_photo])


class BerthSerializer(serializers.ModelSerializer):
    class Meta:
        model = Berth
        fields = "__all__"


class VesselCallSerializer(CleanedModelSerializer):
    vessel_name = serializers.CharField(source="vessel.name", read_only=True)
    berth_name = serializers.CharField(source="berth.name", read_only=True)

    class Meta:
        model = VesselCall
        fields = "__all__"
        read_only_fields = ["status"]  # worked out from ata/atd, see the model

    def save(self, **kwargs):
        # clean() already catches ordinary clashes. This is the safety net for
        # two requests passing clean() at the same instant: the database
        # constraints refuse the second one, and we turn that into a normal
        # 400 message instead of a server error.
        try:
            with transaction.atomic():
                return super().save(**kwargs)
        except IntegrityError as exc:
            text = str(exc)
            if "no_overlapping_berth_bookings" in text:
                message = "This berth is already booked in that window."
            elif "vesselcall_departure_after_arrival" in text:
                message = "Departure must be after arrival."
            else:
                raise
            raise serializers.ValidationError({"non_field_errors": [message]})


class YardSlotSerializer(serializers.ModelSerializer):
    label = serializers.CharField(source="__str__", read_only=True)

    class Meta:
        model = YardSlot
        fields = "__all__"


class TariffSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tariff
        fields = "__all__"


class ContainerSerializer(serializers.ModelSerializer):
    slot_label = serializers.StringRelatedField(source="slot", read_only=True)
    storage_charge = serializers.SerializerMethodField()

    class Meta:
        model = Container
        fields = "__all__"

    def get_storage_charge(self, obj):
        # None when arrived_at or a matching Tariff is missing
        return obj.storage_charge()


class GateEventSerializer(CleanedModelSerializer):
    container_number = serializers.CharField(source="container.number", read_only=True)

    class Meta:
        model = GateEvent
        fields = "__all__"
        read_only_fields = ("timestamp",)


class InvoiceLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceLine
        fields = ["id", "description", "quantity", "unit", "unit_price_kes", "amount_kes"]


class PaymentSerializer(serializers.ModelSerializer):
    phone = serializers.CharField(source="phone_masked", read_only=True)
    invoice_number = serializers.CharField(source="invoice.number", read_only=True)

    class Meta:
        model = Payment
        fields = [
            "id", "invoice", "invoice_number", "reference", "method", "phone",
            "card_brand", "cheque_number", "bank_name",
            "amount_kes", "status", "receipt", "failure_reason",
            "created_at", "completed_at",
        ]


class PayRequestSerializer(serializers.Serializer):
    """What the browser may send to pay: the method and a phone number.

    There is deliberately no amount: the server takes it from the invoice.
    """

    method = serializers.ChoiceField(choices=Payment.Method.choices)
    phone = serializers.CharField(required=False, allow_blank=True, max_length=20)
    card_brand = serializers.ChoiceField(
        choices=Payment.CardBrand.choices, required=False, allow_blank=True
    )
    cheque_number = serializers.CharField(
        required=False, allow_blank=True, max_length=30
    )
    bank_name = serializers.CharField(required=False, allow_blank=True, max_length=80)


class SimulateSerializer(serializers.Serializer):
    outcome = serializers.ChoiceField(choices=["success", "failed", "cancelled"])


class InvoiceSerializer(serializers.ModelSerializer):
    number = serializers.CharField(read_only=True)
    lines = InvoiceLineSerializer(many=True, read_only=True)
    vessel_call = serializers.IntegerField(source="vessel_call_id", read_only=True)
    vessel_name = serializers.CharField(source="vessel_call.vessel.name", read_only=True)
    imo_number = serializers.CharField(source="vessel_call.vessel.imo_number", read_only=True)
    berth_name = serializers.CharField(source="vessel_call.berth.name", read_only=True, default=None)
    arrived = serializers.DateTimeField(source="vessel_call.ata", read_only=True)
    departed = serializers.DateTimeField(source="vessel_call.atd", read_only=True)
    payment_status = serializers.CharField(read_only=True)
    payments = PaymentSerializer(many=True, read_only=True)

    class Meta:
        model = Invoice
        fields = [
            "id", "number", "vessel_call", "vessel_name", "imo_number",
            "berth_name", "arrived", "departed", "issued_at", "lines",
            "subtotal_kes", "tax_name", "tax_rate_percent", "tax_kes", "total_kes",
            "payment_status", "payments",
        ] 