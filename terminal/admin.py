from django.contrib import admin

from .models import (
    Berth,
    Container,
    BillingSettings,
    GateEvent,
    Invoice,
    Payment,
    Tariff,
    Vessel,
    VesselCall,
    YardSlot,
)


@admin.register(Vessel)
class VesselAdmin(admin.ModelAdmin):
    list_display = ("name", "imo_number", "length_m", "draft_m")


@admin.register(Berth)
class BerthAdmin(admin.ModelAdmin):
    list_display = ("name", "length_m", "max_draft_m", "latitude", "longitude")


@admin.register(VesselCall)
class VesselCallAdmin(admin.ModelAdmin):
    list_display = ("vessel", "berth", "eta", "etd", "status")
    readonly_fields = ("status",)  # worked out from the actual times


@admin.register(YardSlot)
class YardSlotAdmin(admin.ModelAdmin):
    list_display = ("block", "bay", "row", "tier")


@admin.register(Container)
class ContainerAdmin(admin.ModelAdmin):
    list_display = (
        "number",
        "size_ft",
        "status",
        "slot",
        "arrived_at",
        "days_stored",
        "storage_fee",
    )

    @admin.display(description="Days stored")
    def days_stored(self, obj):
        charge = obj.storage_charge()
        return "-" if charge is None else charge["days_stored"]

    @admin.display(description="Storage fee (KES)")
    def storage_fee(self, obj):
        charge = obj.storage_charge()
        return "-" if charge is None else charge["amount_kes"]


@admin.register(GateEvent)
class GateEventAdmin(admin.ModelAdmin):
    list_display = ("container", "direction", "truck_plate", "timestamp")


@admin.register(Tariff)
class TariffAdmin(admin.ModelAdmin):
    list_display = ("size_ft", "free_days", "daily_rate_kes")


@admin.register(BillingSettings)
class BillingSettingsAdmin(admin.ModelAdmin):
    list_display = (
        "berth_hire_per_metre_day_kes",
        "port_dues_per_metre_kes",
        "pilotage_towage_kes",
        "tax_name",
        "tax_rate_percent",
    )

    def has_add_permission(self, request):
        # One row only: edit the existing one.
        return not BillingSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


class InvoiceLineInline(admin.TabularInline):
    model = Invoice.lines.rel.related_model
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    """Invoices are a record: look, do not edit."""

    list_display = ("number", "vessel_call", "issued_at", "subtotal_kes", "tax_kes", "total_kes")
    inlines = [InvoiceLineInline]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    """Payments are a record: look, do not edit. (Simulated payments only.)"""

    list_display = ("reference", "invoice", "method", "amount_kes", "status", "completed_at")
    list_filter = ("status", "method")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False 