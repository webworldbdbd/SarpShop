import csv
from django.core.management.base import BaseCommand
from django.db import transaction
from shop.models import Location

class Command(BaseCommand):
    help = "CSV columns: division,district,upazila,union"
    def add_arguments(self, parser):
        parser.add_argument("path")
    @transaction.atomic
    def handle(self, *args, path, **options):
        with open(path, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                parent = None
                for key in ("division", "district", "upazila", "union"):
                    name = (row.get(key) or "").strip()
                    if not name:
                        break
                    parent = Location.objects.get_or_create(parent=parent, name=name)[0]
        self.stdout.write("Import finished")
