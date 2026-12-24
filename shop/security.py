import re
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import BlockedNumber, Order


def norm_phone(phone):
    """Last 11 digits, so +8801712345678 and 01712345678 match."""
    return re.sub(r"\D", "", phone or "")[-11:]


def client_ip(request):
    if getattr(settings, "TRUST_PROXY_IP", False):
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",")[0].strip() or None
    return request.META.get("REMOTE_ADDR") or None


def order_guard(request, phone, site):
    """Returns a message when this order must be refused, otherwise None."""
    if BlockedNumber.objects.filter(phone=norm_phone(phone)).exists():
        return "দুঃখিত, এই নম্বরে এখন অর্ডার নেওয়া যাচ্ছে না। অনুগ্রহ করে আমাদের সাথে যোগাযোগ করুন। / Sorry, we cannot take orders for this number. Please contact us."
    ip = client_ip(request)
    if site.protect_orders and ip and not request.user.is_staff:
        recent = Order.objects.filter(ip=ip, created__gte=timezone.now() - timedelta(hours=1)).count()
        if recent >= site.max_orders_per_hour:
            return f"এক ঘণ্টায় সর্বোচ্চ {site.max_orders_per_hour}টি অর্ডার নেওয়া যায়। কিছুক্ষণ পরে চেষ্টা করুন বা আমাদের ফোন করুন। / Order limit reached ({site.max_orders_per_hour} per hour). Please try again later or call us."
    return None


def phone_stats(phone):
    """Order history of this phone number on this site only."""
    last = norm_phone(phone)[-10:]
    orders = Order.objects.filter(phone__endswith=last) if last else Order.objects.none()
    delivered = orders.filter(status="Delivered").count()
    bad = orders.filter(status__in=("Cancelled", "Returned")).count()
    finished = delivered + bad
    rate = round(delivered * 100 / finished) if finished else None
    if not orders.exists():
        verdict = "new"
    elif rate is None:
        verdict = "running"
    elif rate >= 80:
        verdict = "safe"
    elif rate >= 50:
        verdict = "caution"
    else:
        verdict = "risky"
    return {"total": orders.count(), "delivered": delivered, "bad": bad, "rate": rate, "verdict": verdict}
