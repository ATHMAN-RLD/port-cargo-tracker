from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from .models import (
    Berth,
    Container,
    GateEvent,
    Invoice,
    Payment,
    Tariff,
    Vessel,
    VesselCall,
    YardSlot,
)
from .serializers import (
    BerthSerializer,
    ContainerSerializer,
    GateEventSerializer,
    InvoiceSerializer,
    PayRequestSerializer,
    PaymentSerializer,
    SimulateSerializer,
    TariffSerializer,
    VesselCallSerializer,
    VesselPhotoSerializer,
    VesselSerializer,
    YardSlotSerializer,
)


class VesselViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Vessel.objects.all().order_by("name")
    serializer_class = VesselSerializer

    @action(detail=True, methods=["post", "delete"], parser_classes=[MultiPartParser])
    def photo(self, request, pk=None):
        """The vessel's photo.

        POST   /api/vessels/<id>/photo/   upload (or replace) the photo
        DELETE /api/vessels/<id>/photo/   remove the photo
        Everything else about a vessel stays read-only.
        """
        vessel = self.get_object()

        if request.method == "DELETE":
            vessel.photo = ""
            vessel.save(update_fields=["photo"])
            return Response(self.get_serializer(vessel).data)

        upload = VesselPhotoSerializer(data=request.data)
        upload.is_valid(raise_exception=True)
        vessel.photo = upload.validated_data["photo"]
        vessel.save()
        return Response(self.get_serializer(vessel).data)


class BerthViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Berth.objects.all().order_by("name")
    serializer_class = BerthSerializer


class VesselCallViewSet(viewsets.ModelViewSet):
    """Full create/read/update/delete: the berth planner needs to book calls."""

    queryset = VesselCall.objects.select_related("vessel", "berth").order_by("eta")
    serializer_class = VesselCallSerializer

    @action(detail=True, methods=["post"])
    def arrive(self, request, pk=None):
        """POST /api/vessel-calls/<id>/arrive/ : the vessel is alongside now."""
        return self._record(pk, "record_arrival")

    @action(detail=True, methods=["post"])
    def depart(self, request, pk=None):
        """POST /api/vessel-calls/<id>/depart/ : the vessel has left now."""
        return self._record(pk, "record_departure")

    def _record(self, pk, method_name):
        # The row is locked while we check and change it, so two people
        # clicking at once cannot both record the same arrival.
        with transaction.atomic():
            call = get_object_or_404(
                VesselCall.objects.select_for_update(), pk=pk
            )
            try:
                getattr(call, method_name)()
            except DjangoValidationError as exc:
                raise serializers.ValidationError(
                    {"non_field_errors": exc.messages}
                )
        call = self.get_queryset().get(pk=call.pk)
        return Response(self.get_serializer(call).data)


class YardSlotViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = YardSlot.objects.all().order_by("block", "bay", "row", "tier")
    serializer_class = YardSlotSerializer


class TariffViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Tariff.objects.all().order_by("size_ft")
    serializer_class = TariffSerializer


class ContainerViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only for now: status changes must come through gate events."""

    queryset = Container.objects.select_related("slot", "vessel_call").order_by(
        "number"
    )
    serializer_class = ContainerSerializer


class GateEventViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """Create and read only. Gate events are a log, so no edit or delete."""

    queryset = GateEvent.objects.select_related("container").order_by("-timestamp")
    serializer_class = GateEventSerializer


class InvoiceViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only: invoices are made by the system when a vessel departs."""

    queryset = (
        Invoice.objects.select_related("vessel_call__vessel", "vessel_call__berth")
        .prefetch_related("lines", "payments")
        .order_by("-issued_at", "-id")
    )
    serializer_class = InvoiceSerializer

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        """POST /api/invoices/<id>/pay/  {"method": "MPESA", "phone": "0712..."}

        Starts a payment. The amount is the invoice total, set by the server.
        The payment stays PENDING until its result arrives (see simulate).
        """
        invoice = self.get_object()
        data = PayRequestSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            details = data.validated_data
            Payment.start(
                invoice,
                details["method"],
                phone=details.get("phone", ""),
                card_brand=details.get("card_brand", ""),
                cheque_number=details.get("cheque_number", ""),
                bank_name=details.get("bank_name", ""),
            )
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"non_field_errors": exc.messages})
        return Response(
            self.get_serializer(self.get_queryset().get(pk=invoice.pk)).data,
            status=201,
        )


class PaymentViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only list of payments. They are made by the invoice's pay action."""

    queryset = Payment.objects.select_related("invoice").order_by("-created_at", "-id")
    serializer_class = PaymentSerializer

    @action(detail=True, methods=["post"])
    def simulate(self, request, pk=None):
        """POST /api/payments/<id>/simulate/  {"outcome": "success"}

        STANDS IN for the payment provider's callback. It exists only while
        PAYMENT_SIMULATOR is on (the default); with it off this answers 404.
        With a real provider the result arrives from the provider, never
        from the browser.
        """
        if not getattr(settings, "PAYMENT_SIMULATOR", True):
            raise Http404("The payment simulator is switched off.")
        payment = self.get_object()
        data = SimulateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            payment.complete(data.validated_data["outcome"])
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"non_field_errors": exc.messages})
        return Response(self.get_serializer(payment).data) 