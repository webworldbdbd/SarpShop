from django.db import transaction
from django.db.models import F

from .models import Order, Product, Variant


def place_order(site, *, name, phone, district="", area="", address="", lines, payment="COD", status="Pending", ip=None):
    """Creates an order from [{"pid", "vid", "name", "qty"}], checking and reducing stock."""
    from .views import delivery_charge
    with transaction.atomic():
        order = Order(name=name or "Customer", phone=phone, district=district, area=area,
                      address=address or "ফোনে নিশ্চিত করা হবে", payment=payment, status=status, ip=ip)
        items, subtotal = [], 0
        for line in lines:
            product = Product.objects.select_for_update().filter(pk=line["pid"], published=True).first()
            if not product or not Product.objects.filter(pk=product.pk, stock_out=False, stock__gte=line["qty"]).update(stock=F("stock") - line["qty"]):
                raise ValueError(f'{line["name"]}: স্টক নেই / out of stock')
            variant = None
            if line.get("vid"):
                variant = Variant.objects.filter(pk=line["vid"], product=product).first()
                if not variant or not Variant.objects.filter(pk=variant.pk, stock__gte=line["qty"]).update(stock=F("stock") - line["qty"]):
                    raise ValueError(f'{line["name"]}: স্টক নেই / out of stock')
            items.append((product, variant, line["qty"]))
            subtotal += product.current_price * line["qty"]
        order.delivery = delivery_charge(site, district, area, subtotal)
        order.total = subtotal + order.delivery
        order.save()
        for product, variant, qty in items:
            order.items.create(product=product, variant=variant, quantity=qty, price=product.current_price, cost=product.cost)
    return order


def create_order_from_lead(lead, site):
    """Turns an incomplete order into a real order."""
    with transaction.atomic():
        order = place_order(site, name=lead.name, phone=lead.phone, district=lead.district, area=lead.area, address=lead.address, lines=lead.cart)
        lead.delete()
    return order
