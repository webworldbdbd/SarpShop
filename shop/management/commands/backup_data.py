from django.core.management.base import BaseCommand
from shop.backup import create_backup

class Command(BaseCommand):
    help = "Saves a compressed copy of all business data (kept 30 days)"
    def handle(self, *args, **options):
        backup = create_backup("auto")
        self.stdout.write(f"Backup saved ({backup.size // 1024} KB)")
