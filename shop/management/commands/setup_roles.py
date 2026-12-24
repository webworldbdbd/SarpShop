from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand

ORDER_VIEW = "view_order view_orderitem view_statushistory "
ROLES = {
    "Order Manager": ORDER_VIEW + "view_incompleteorder change_incompleteorder change_order view_returnrequest change_returnrequest view_courier",
    "Product Manager": " ".join(f"{a}_{m}" for a in ("view", "add", "change", "delete") for m in ("product", "variant", "category", "brand", "productimage", "productvideo")) + " view_review change_review view_searchword add_searchword change_searchword view_searchmiss",
    "Inventory Manager": "view_product change_product view_variant add_variant change_variant view_purchase add_purchase view_supplier add_supplier change_supplier",
    "Accountant": ORDER_VIEW + "view_profit view_expense add_expense change_expense view_refund add_refund view_purchase change_purchase view_supplier",
    "Customer Support": ORDER_VIEW + "view_returnrequest view_review",
}

class Command(BaseCommand):
    help = "Create or reset the staff role groups"
    def handle(self, *args, **options):
        shop = Permission.objects.filter(content_type__app_label="shop").exclude(content_type__model="staffaccess")
        roles = {name: shop.filter(codename__in=codes.split()) for name, codes in ROLES.items()}
        roles["Manager"] = shop.exclude(codename__startswith="delete_")
        roles["Guest Admin"] = shop.filter(codename__startswith="view_").exclude(codename="view_profit").exclude(content_type__model__in=["expense", "purchase", "refund", "supplier", "profile", "subscriber", "contactmessage", "loginlog", "savedaddress", "campaign", "incompleteorder", "trashedorder", "backup"])
        Group.objects.filter(name="Admin").delete()  # only one main admin exists
        for name, perms in roles.items():
            Group.objects.get_or_create(name=name)[0].permissions.set(perms)
        self.stdout.write(f"{len(roles)} roles ready")
