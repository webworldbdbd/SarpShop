from datetime import timedelta
from django.core.management.base import BaseCommand
from django.db.models import ProtectedError
from django.utils import timezone
from shop.models import Order

class Command(BaseCommand):
    help = "Deletes orders that stayed in the trash for more than 30 days"
    def handle(self, *args, **options):
        removed = 0
        for order in Order.all_objects.filter(deleted_at__lt=timezone.now() - timedelta(days=30)):
            try:
                order.delete()
                removed += 1
            except ProtectedError:
                pass
        self.stdout.write(f"{removed} order(s) removed")
