from django.core.management.base import BaseCommand

from terminal.models import Invoice, VesselCall


class Command(BaseCommand):
    help = "Make invoices for departed vessel calls that do not have one yet."

    def handle(self, *args, **options):
        made = 0
        for call in VesselCall.objects.filter(atd__isnull=False, invoice__isnull=True):
            if Invoice.create_for_call(call):
                made += 1
        self.stdout.write(f"Made {made} invoice(s).") 