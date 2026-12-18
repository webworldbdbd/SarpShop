import csv
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from shop.models import Category, Product

class Command(BaseCommand):
    help = "CSV columns: sku,name,category,price,stock"

    def add_arguments(self, parser):
        parser.add_argument("path")

    @transaction.atomic
    def handle(self, *args, path, **options):
        with open(path, encoding="utf-8-sig", newline="") as f:
            for line, row in enumerate(csv.DictReader(f), 2):
                try:
                    category = Category.objects.get_or_create(name=row["category"].strip())[0]
                    product = Product.objects.filter(sku=row["sku"].strip()).first() or Product(sku=row["sku"].strip())
                    product.name, product.category = row["name"].strip(), category
                    product.price, product.stock = int(row["price"]), int(row["stock"])
                    if product.pk and product.variants.exists():
                        product.stock = Product.objects.get(pk=product.pk).stock
                    product.full_clean()
                    product.save()
                except Exception as e:
                    raise CommandError(f"Line {line}: {e}. Nothing was imported.")
        self.stdout.write("Import finished")
