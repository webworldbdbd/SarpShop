import math
import re
import secrets
from datetime import date, timedelta
from django import forms
from django.urls import reverse
from django.http import Http404, HttpResponse, JsonResponse
from django.utils.http import url_has_allowed_host_and_scheme
from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.auth.forms import UserCreationForm
from django.db.models import Avg, ExpressionWrapper, IntegerField, Case, Count, Q, Sum, When
from django.utils import timezone
from django.contrib import admin, messages
from django.db import transaction
from django.db.models import F
from django.shortcuts import get_object_or_404, redirect, render
from .forms import AddressForm, CheckoutForm, ContactForm, ProfileForm, RegisterForm, ReviewForm
from .models import *

from . import telegram
from .leads import create_order_from_lead, place_order
from .search import log_miss, search
from .security import client_ip, norm_phone, order_guard, phone_stats

def lang(request):
    return request.session.get("lang", "bn")

def tr(request, bn, en):
    return en if lang(request) == "en" else bn

def site_settings():
    return SiteSettings.objects.first() or SiteSettings()

def common(request):
    return {"site": site_settings(), "cart_count": sum(request.session.get("cart", {}).values()), "nav_categories": Category.objects.filter(active=True, parent=None), "menus": MenuLink.objects.filter(active=True).order_by("order"), "contacts": Contact.objects.filter(active=True).order_by("order"), "pages": Page.objects.all(), "socials": SocialLink.objects.filter(active=True).order_by("order")}

def live():
    return Product.objects.filter(published=True, category__active=True).exclude(category__parent__active=False).filter(Q(publish_at__isnull=True) | Q(publish_at__lte=timezone.now()))

def home(request):
    items = live().order_by("-id")
    q, c = request.GET.get("q", "").strip(), request.GET.get("c", "")
    if q:
        items = search(items, q)
        if not items.exists():
            log_miss(q)
    if c.isdecimal(): items = items.filter(Q(category_id=c) | Q(category__parent_id=c))
    g = request.GET
    b, low, high = g.get("brand", ""), g.get("min", ""), g.get("max", "")
    active = Q(sale_price__isnull=False) & (Q(sale_ends__isnull=True) | Q(sale_ends__gt=timezone.now()))
    items = items.annotate(sell=Case(When(active, then="sale_price"), default="price"))
    if g.get("offers"): items = items.filter(active)
    if b.isdecimal(): items = items.filter(brand_id=b)
    if low.isdecimal(): items = items.filter(sell__gte=int(low))
    if high.isdecimal(): items = items.filter(sell__lte=int(high))
    if g.get("instock"): items = items.filter(stock__gt=0, stock_out=False)
    if g.get("rating") in ("3", "4"):
        good = Review.objects.filter(approved=True).values("product").annotate(a=Avg("rating")).filter(a__gte=int(g["rating"])).values("product")
        items = items.filter(pk__in=good)
    order = {"low": "sell", "high": "-sell"}.get(g.get("sort"))
    if order: items = items.order_by(order, "-id")
    elif g.get("sort") == "rated":
        items = items.annotate(avg=Avg("reviews__rating", filter=Q(reviews__approved=True))).order_by(F("avg").desc(nulls_last=True), "-id")
    elif g.get("sort") == "popular":
        items = items.annotate(sold=Sum("orderitem__quantity", filter=~Q(orderitem__order__status__in=CLOSED))).order_by(F("sold").desc(nulls_last=True), "-id")
    filtered = any(g.values())
    blocks = []
    if not filtered:
        if not HomeSection.objects.exists():
            titles = {"flash": "বিশেষ অফার", "new": "নতুন পণ্য", "best": "বেশি বিক্রিত", "products": "সব পণ্য", "categories": "ক্যাটাগরি"}
            HomeSection.objects.bulk_create([HomeSection(key=k, title=titles.get(k, ""), order=n) for n, (k, _) in enumerate(HomeSection.KEYS)])
        for s in HomeSection.objects.filter(active=True).order_by("order", "id"):
            if s.key == "flash": data = live().filter(active)[:s.limit]
            elif s.key == "new": data = live().order_by("-id")[:s.limit]
            elif s.key == "best": data = live().annotate(sold=Sum("orderitem__quantity", filter=~Q(orderitem__order__status__in=CLOSED))).filter(sold__gt=0).order_by("-sold")[:s.limit]
            elif s.key == "products": data = items[:48]
            else: data = None
            blocks.append((s, data))
    return render(request, "home.html", {"products": items[:48], "filtered": filtered, "blocks": blocks, "brands": Brand.objects.all(), "subcategories": Category.objects.filter(parent_id=num(c), active=True) if c else [], "banners": Banner.objects.filter(active=True).order_by("order")})

def product(request, pk):
    p = get_object_or_404(live(), pk=pk)
    bought = request.user.is_authenticated and OrderItem.objects.filter(product=p, order__user=request.user, order__status="Delivered").exists()
    form = ReviewForm(request.POST or None, lang=lang(request)) if bought else None
    if form and form.is_valid():
        Review.objects.update_or_create(user=request.user, product=p, defaults={**form.cleaned_data, "approved": False})
        messages.success(request, tr(request, "রিভিউ জমা হয়েছে, অনুমোদনের অপেক্ষায়।", "Review submitted. It will appear after approval."))
        return redirect("product", pk=pk)
    return render(request, "product.html", {"p": p, "form": form, "reviews": p.reviews.filter(approved=True).select_related("user")})

def num(x):
    return int(x) if x.isdecimal() else 0

def save_cart(request):
    if request.user.is_authenticated:
        SavedCart.objects.update_or_create(user=request.user, defaults={"data": request.session.get("cart", {})})

def cart_lines(request):
    lines = []
    for key, qty in request.session.get("cart", {}).items():
        pid, _, vid = key.partition(":")
        p = live().filter(pk=num(pid)).first()
        if not p: continue
        var = p.variants.filter(pk=num(vid)).first()
        if not var and (vid or p.variants.exists()): continue
        lines.append((p, qty, p.current_price * qty, var, key))
    return lines, sum(l[2] for l in lines)

def cart(request):
    if request.method == "POST":
        data = request.session.get("cart", {})
        p = get_object_or_404(live(), pk=num(request.POST.get("id", "")))
        var = None
        if p.variants.exists():
            var = get_object_or_404(p.variants, pk=num(request.POST.get("variant", "")))
        key = f"{p.pk}:{var.pk}" if var else str(p.pk)
        try: qty = int(request.POST.get("qty", 1))
        except ValueError: qty = 1
        if request.POST.get("add"): qty = data.get(key, 0) + 1
        qty = max(0, min(qty, var.stock if var else p.available))
        if qty: data[key] = qty
        else: data.pop(key, None)
        request.session["cart"] = data
        save_cart(request)
        if qty and not request.POST.get("buy"):
            request.session["px_add"] = {"name": p.name, "value": p.current_price * qty}
        return redirect("checkout" if request.POST.get("buy") else "cart")
    lines, subtotal = cart_lines(request)
    return render(request, "cart.html", {"lines": lines, "subtotal": subtotal, "added": request.session.pop("px_add", None)})

def delivery_charge(s, district, area, subtotal):
    zones = DeliveryZone.objects.filter(district__iexact=district.strip())
    z = zones.filter(area__iexact=area.strip()).first() or zones.filter(area="").first()
    if z: return 0 if z.free_over is not None and subtotal >= z.free_over else z.charge
    return s.delivery_kushtia if district.strip().lower() in ("kushtia", "কুষ্টিয়া") else s.delivery_outside

def checkout(request):
    lines, subtotal = cart_lines(request)
    if not lines: return redirect("cart")
    form = CheckoutForm(request.POST or None, lang=lang(request), site=site_settings(), initial={"email": request.user.email, **(Profile.objects.filter(user=request.user).values("name", "phone", "district", "area", "address").first() or {})} if request.user.is_authenticated else None)
    if request.method == "POST" and form.is_valid() and request.POST.get("token") == request.session.pop("token", None):
        blocked = order_guard(request, form.cleaned_data["phone"], site_settings())
        if blocked:
            messages.error(request, blocked)
            return redirect("checkout")
        try:
            with transaction.atomic():
                order = form.save(commit=False)
                s = site_settings()
                order.delivery = delivery_charge(s, order.district, order.area, subtotal)
                order.user = request.user if request.user.is_authenticated else None
                order.ip = client_ip(request)
                if s.auto_hold_risky and phone_stats(order.phone)["verdict"] == "risky":
                    order.status = "Hold"
                order.save()
                total = order.delivery
                for p, qty, _, var, _ in lines:
                    p = Product.objects.select_for_update().get(pk=p.pk)
                    updated = Product.objects.filter(pk=p.pk, published=True, stock_out=False, stock__gte=qty).update(stock=F("stock") - qty)
                    if not updated: raise ValueError(p.name)
                    if var and not Variant.objects.filter(pk=var.pk, stock__gte=qty).update(stock=F("stock") - qty):
                        raise ValueError(f"{p.name} ({var.name})")
                    order.items.create(product=p, variant=var, quantity=qty, price=p.current_price, cost=p.cost)
                    total += p.current_price * qty
                code = form.cleaned_data["coupon"].strip().upper()
                if code:
                    goods = total - order.delivery
                    c = Coupon.objects.select_for_update().filter(code=code, expires__gte=timezone.localdate(), used__lt=F("limit"), min_order__lte=goods).first()
                    if not c: raise LookupError
                    order.discount = goods * c.percent // 100
                    total -= order.discount
                    Coupon.objects.filter(pk=c.pk).update(used=F("used") + 1)
                order.total = total
                order.save()
        except LookupError:
            messages.error(request, tr(request, "কুপনটি প্রযোজ্য নয়।", "This coupon cannot be used."))
            return redirect("checkout")
        except ValueError as e:
            messages.error(request, f"{e}: " + tr(request, "পর্যাপ্ত স্টক নেই।", "not enough stock."))
            return redirect("cart")
        request.session["cart"] = {}
        save_cart(request)
        IncompleteOrder.objects.filter(phone=norm_phone(order.phone)).delete()
        telegram.order_placed(order)
        return render(request, "track.html", {"order": order, "placed": True})
    token = request.session["token"] = secrets.token_hex(16)
    return render(request, "checkout.html", {"form": form, "lines": lines, "subtotal": subtotal, "token": token, "tree": location_tree(), "addresses": list(SavedAddress.objects.filter(user=request.user).values("label", "name", "phone", "division", "district", "area", "union", "address")) if request.user.is_authenticated else []})

def track(request):
    order = None
    if request.method == "POST":
        oid = request.POST.get("id", "")
        if oid.isdecimal():
            order = Order.objects.filter(pk=oid, phone=request.POST.get("phone", "").strip()).first()
        if not order: messages.error(request, tr(request, "অর্ডার পাওয়া যায়নি। আইডি ও ফোন নম্বর মিলিয়ে দেখুন।", "Order not found. Check the ID and phone number."))
    return render(request, "track.html", {"order": order})

def register(request):
    form = RegisterForm(request.POST or None, lang=lang(request))
    if form.is_valid():
        login(request, form.save())
        return redirect("account")
    return render(request, "auth.html", {"form": form, "title": "রেজিস্টার", "title_en": "Register"})

@login_required
def account(request):
    return render(request, "account.html", {
        "orders": Order.objects.filter(user=request.user).order_by("-id").prefetch_related("history"),
        "wishes": Wishlist.objects.filter(user=request.user, product__published=True).select_related("product")})

@login_required
def wish(request, pk):
    if request.method == "POST":
        item, new = Wishlist.objects.get_or_create(user=request.user, product=get_object_or_404(live(), pk=pk))
        if not new: item.delete()
        messages.success(request, tr(request, "উইশলিস্টে যোগ হয়েছে।", "Added to wishlist.") if new else tr(request, "উইশলিস্ট থেকে বাদ দেওয়া হয়েছে।", "Removed from wishlist."))
    back = request.META.get("HTTP_REFERER", "")
    return redirect(back if url_has_allowed_host_and_scheme(back, {request.get_host()}) else "account")

def day(text):
    try:
        return date.fromisoformat(text) if text else None
    except ValueError:
        return None

def week_sales():
    today = timezone.localdate()
    days = [today - timedelta(days=i) for i in range(6, -1, -1)]
    totals = [(d, sum(o.total for o in Order.objects.filter(created__date=d).exclude(status__in=CLOSED))) for d in days]
    top = max(n for _, n in totals) or 1
    return [{"day": d, "total": n, "height": n * 100 // top} for d, n in totals]

STATUS_COLORS = {"Pending": "#f59e0b", "Hold": "#64748b", "Confirmed": "#3b82f6", "Processing": "#8b5cf6", "Ready for Shipment": "#06b6d4", "Shipped": "#0ea5e9", "Out for Delivery": "#14b8a6", "Delivered": "#22c55e", "Cancelled": "#ef4444", "Returned": "#f97316", "Refunded": "#a855f7"}

def donut():
    rows = list(Order.objects.values_list("status").annotate(n=Count("id")).order_by("-n"))
    total = sum(n for _, n in rows)
    if not total: return "", []
    parts, legend, start = [], [], 0.0
    for status, n in rows:
        end = start + n * 100 / total
        color = STATUS_COLORS.get(status, "#999999")
        parts.append(f"{color} {start:.2f}% {end:.2f}%")
        legend.append((status, n, color))
        start = end
    return ", ".join(parts), legend

@login_required
@permission_required("shop.view_expense", raise_exception=True)
def report(request):
    donut_css, donut_legend = donut()
    start, end = day(request.GET.get("from")), day(request.GET.get("to"))
    done = Order.objects.filter(status="Delivered")
    if start: done = done.filter(created__date__gte=start)
    if end: done = done.filter(created__date__lte=end)
    items = OrderItem.objects.filter(order__in=done)
    revenue = sum(o.total for o in done)
    cost = sum(i.cost * i.quantity for i in items)
    refund_qs = Refund.objects.filter(order__in=done)
    refunds = refund_qs.aggregate(s=Sum("amount"))["s"] or 0
    revenue -= refunds
    expense_qs = Expense.objects.all()
    if start: expense_qs = expense_qs.filter(date__gte=start)
    if end: expense_qs = expense_qs.filter(date__lte=end)
    expenses = expense_qs.aggregate(s=Sum("amount"))["s"] or 0
    dues = sum(p.quantity * p.unit_cost - p.paid for p in Purchase.objects.all())
    stock_now = stock_rows(site_settings())
    order_profit = sum(o.profit(site_settings())["profit"] for o in done.prefetch_related("items"))
    cards = [("বিক্রি (ডেলিভার্ড)", revenue), ("অর্ডার থেকে আনুমানিক লাভ", order_profit), ("পণ্যের খরচ", cost), ("অন্যান্য খরচ", expenses), ("আনুমানিক লাভ", revenue - cost - expenses), ("সাপ্লায়ার বাকি", dues)]
    return render(request, "report.html", {"cards": cards, "donut": donut_css, "legend": donut_legend, "week": week_sales(), "start": start, "end": end, "admin_url": settings.ADMIN_URL, "pending": Order.objects.filter(status="Pending").count(),
        "statuses": Order.objects.values("status").annotate(n=Count("id")).order_by("-n"), "all": Order.objects.count(),
        "recent": Order.objects.order_by("-id")[:8],
        "top": items.values("product__name", "product__category__name").annotate(n=Sum("quantity"), profit=Sum(ExpressionWrapper((F("price") - F("cost")) * F("quantity"), output_field=IntegerField()))).order_by("-n")[:5],
        "rated": Product.objects.annotate(r=Avg("reviews__rating", filter=Q(reviews__approved=True))).filter(r__isnull=False).order_by("-r")[:5],
        "counts": [("অর্ডার দেওয়ার সময় হয়েছে (পণ্য)", sum(1 for r in stock_now if r["need"])), ("অসম্পূর্ণ অর্ডার (নতুন)", IncompleteOrder.objects.filter(status="New").count()), ("মোট পণ্য", Product.objects.count()), ("স্টকে আছে", Product.objects.filter(stock__gt=0, stock_out=False).count()), ("স্টক শেষ", Product.objects.filter(Q(stock=0) | Q(stock_out=True)).count())] + [(label, Order.objects.filter(status=code).count()) for code, label in (("Pending", "কনফার্মের অপেক্ষায়"), ("Processing", "প্রসেসিং"), ("Ready for Shipment", "পাঠানোর জন্য প্রস্তুত"), ("Delivered", "ডেলিভার্ড"), ("Refunded", "রিফান্ডেড"))], "low": Product.objects.filter(stock__lte=site_settings().low_stock_threshold)})

def page(request, slug):
    return render(request, "page.html", {"page": get_object_or_404(Page, slug=slug)})

@login_required
def return_order(request, pk):
    order = get_object_or_404(Order, pk=pk, user=request.user, status="Delivered")
    reason = request.POST.get("reason", "").strip()[:300]
    if request.method == "POST" and reason:
        ReturnRequest.objects.get_or_create(order=order, defaults={"reason": reason})
        messages.success(request, tr(request, "রিটার্ন অনুরোধ জমা হয়েছে।", "Return request submitted."))
    return redirect("account")

def set_language(request, code):
    request.session["lang"] = "en" if code == "en" else "bn"
    back = request.META.get("HTTP_REFERER", "/")
    return redirect(back if url_has_allowed_host_and_scheme(back, {request.get_host()}) else "/")

def robots(request):
    return HttpResponse(f"User-agent: *\nDisallow: /cart/\nDisallow: /checkout/\nSitemap: {request.build_absolute_uri('/sitemap.xml')}\n", content_type="text/plain")

def sitemap(request):
    paths = ["/"] + [f"/product/{pk}/" for pk in live().values_list("pk", flat=True)] + [f"/page/{s}/" for s in Page.objects.values_list("slug", flat=True)]
    urls = "".join(f"<url><loc>{request.build_absolute_uri(p)}</loc></url>" for p in paths)
    return HttpResponse(f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>', content_type="application/xml")

@login_required
def profile(request):
    obj = Profile.objects.filter(user=request.user).first() or Profile(user=request.user)
    form = ProfileForm(request.POST or None, instance=obj)
    if form.is_valid():
        form.save()
        messages.success(request, tr(request, "ঠিকানা সেভ হয়েছে।", "Address saved."))
        return redirect("account")
    return render(request, "profile.html", {"form": form})

@login_required
@permission_required("shop.view_order", raise_exception=True)
def invoice(request, pk):
    return render(request, "invoice.html", {"order": get_object_or_404(Order, pk=pk)})

def subscribe(request):
    if request.method == "POST":
        try:
            email = forms.EmailField().clean(request.POST.get("email", "")).lower()
        except forms.ValidationError:
            messages.error(request, tr(request, "সঠিক ইমেইল দিন।", "Enter a valid email."))
        else:
            sub, _ = Subscriber.objects.get_or_create(email=email)
            if not sub.active:
                sub.active = True
                sub.save(update_fields=["active"])
            messages.success(request, tr(request, "সাবস্ক্রাইব করা হয়েছে।", "Subscribed."))
    return redirect("home")

def contact(request):
    form = ContactForm(request.POST or None, lang=lang(request))
    if form.is_valid():
        form.save()
        messages.success(request, tr(request, "আপনার বার্তা পাঠানো হয়েছে।", "Your message was sent."))
        return redirect("contact")
    return render(request, "contact.html", {"form": form})

def location_tree():
    children = {}
    for pk, parent, name in Location.objects.values_list("pk", "parent_id", "name"):
        children.setdefault(parent, []).append((pk, name))
    def build(parent):
        return {name: build(pk) for pk, name in children.get(parent, [])}
    return build(None)

def quote(request):
    lines, subtotal = cart_lines(request)
    delivery = delivery_charge(site_settings(), request.GET.get("district", ""), request.GET.get("area", ""), subtotal)
    code = request.GET.get("coupon", "").strip().upper()
    c = Coupon.objects.filter(code=code, expires__gte=timezone.localdate(), used__lt=F("limit"), min_order__lte=subtotal).first() if code else None
    discount = subtotal * c.percent // 100 if c else 0
    return JsonResponse({"delivery": delivery, "discount": discount, "total": subtotal + delivery - discount})

def health(request):
    SiteSettings.objects.exists()
    return HttpResponse("ok", content_type="text/plain")

def quick(request, pk):
    return render(request, "quick.html", {"p": get_object_or_404(live(), pk=pk)})

def compare(request):
    ids = request.session.get("compare", [])
    if request.method == "POST":
        pk = num(request.POST.get("id", ""))
        if pk in ids: ids.remove(pk)
        elif not live().filter(pk=pk).exists(): pass
        elif len(ids) >= 4: messages.error(request, tr(request, "সর্বোচ্চ ৪টি পণ্য তুলনা করা যায়।", "You can compare up to 4 products."))
        else: ids.append(pk)
        request.session["compare"] = ids
        back = request.META.get("HTTP_REFERER", "")
        if request.POST.get("stay") and url_has_allowed_host_and_scheme(back, {request.get_host()}): return redirect(back)
        return redirect("compare")
    found = {p.pk: p for p in live().filter(pk__in=ids).prefetch_related("variants").select_related("brand", "category")}
    return render(request, "compare.html", {"products": [found[i] for i in ids if i in found]})

def manifest(request):
    s = site_settings()
    data = {"name": s.name, "short_name": s.name[:12], "start_url": "/", "display": "standalone", "background_color": "#ffffff", "theme_color": s.main_color}
    if s.logo:
        data["icons"] = [{"src": s.logo.url, "sizes": "512x512", "type": "image/png", "purpose": "any"}]
    return JsonResponse(data, content_type="application/manifest+json")

def service_worker(request):
    js = "self.addEventListener('install',()=>self.skipWaiting());self.addEventListener('activate',e=>e.waitUntil(clients.claim()));self.addEventListener('fetch',()=>{});"
    return HttpResponse(js, content_type="application/javascript")

@login_required
def addresses(request):
    if request.method == "POST" and request.POST.get("delete", "").isdigit():
        SavedAddress.objects.filter(user=request.user, pk=request.POST["delete"]).delete()
        return redirect("addresses")
    form = AddressForm(request.POST or None, lang=lang(request))
    if form.is_valid():
        address = form.save(commit=False)
        address.user = request.user
        address.save()
        messages.success(request, tr(request, "ঠিকানা সেভ হয়েছে।", "Address saved."))
        return redirect("addresses")
    return render(request, "addresses.html", {"form": form, "saved": SavedAddress.objects.filter(user=request.user)})

def unsubscribe(request, token):
    from django.core import signing
    try:
        email = signing.loads(token, salt="unsub")
    except signing.BadSignature:
        raise Http404
    Subscriber.objects.filter(email=email).update(active=False)
    return render(request, "message.html", {"text": tr(request, "আপনার সাবস্ক্রিপশন বন্ধ করা হয়েছে।", "You have been unsubscribed.")})

def lead(request):
    """Remembers the phone number and cart of a visitor who started checkout."""
    phone = norm_phone(request.POST.get("phone", ""))
    lines, subtotal = cart_lines(request)
    if request.method != "POST" or request.user.is_staff or not lines or not re.match(r"^01[3-9]\d{8}$", phone):
        return JsonResponse({"ok": False})
    cart = [{"pid": p.pk, "vid": var.pk if var else None, "name": p.name, "variant": var.name if var else "", "qty": qty, "price": p.current_price} for p, qty, _, var, _ in lines]
    fields = {"name": request.POST.get("name", "")[:100], "district": request.POST.get("district", "")[:60], "area": request.POST.get("area", "")[:80], "address": request.POST.get("address", "")[:300], "cart": cart, "total": subtotal}
    open_lead = IncompleteOrder.objects.filter(phone=phone).order_by("-id").first()
    if open_lead:
        for key, value in fields.items():
            setattr(open_lead, key, value)
        open_lead.save()
    else:
        IncompleteOrder.objects.create(phone=phone, **fields)
    return JsonResponse({"ok": True})

@login_required
@permission_required("shop.view_order", raise_exception=True)
def label(request, pk):
    order = get_object_or_404(Order, pk=pk)
    return render(request, "label.html", {"order": order, "collect": 0 if order.paid else order.total})

@login_required
@permission_required("shop.add_order", raise_exception=True)
def new_order(request):
    options = []
    for p in live().filter(stock__gt=0, stock_out=False).prefetch_related("variants"):
        variants = [x for x in p.variants.all() if x.stock]
        if p.variants.all():
            options += [(f"{p.pk}:{x.pk}", f"{p.name} ({x.name}), stock {x.stock}") for x in variants]
        else:
            options.append((str(p.pk), f"{p.name}, stock {p.stock}"))
    if request.method == "POST":
        lines = []
        for key, qty in zip(request.POST.getlist("item"), request.POST.getlist("qty")):
            pid, _, vid = key.partition(":")
            product = Product.objects.filter(pk=num(pid)).first()
            if product and num(qty) > 0:
                lines.append({"pid": product.pk, "vid": num(vid) or None, "name": product.name, "qty": num(qty)})
        phone = norm_phone(request.POST.get("phone", ""))
        name = request.POST.get("name", "").strip()
        if not lines or not name or not re.match(r"^01[3-9]\d{8}$", phone):
            messages.error(request, "Customer name, a valid phone number and at least one product are required.")
        else:
            try:
                order = place_order(site_settings(), name=name[:100], phone=phone, district=request.POST.get("district", "")[:60], area=request.POST.get("area", "")[:80],
                                    address=request.POST.get("address", "")[:500], lines=lines, payment=request.POST.get("payment", "COD")[:30])
                messages.success(request, f"Order #{order.pk} created.")
                return redirect("admin:shop_order_change", order.pk)
            except ValueError as problem:
                messages.error(request, str(problem))
    context = {**admin.site.each_context(request), "title": "New order", "options": options, "rows": range(5),
               "payments": [x.name for x in PaymentMethod.objects.filter(active=True)]}
    return render(request, "new_order.html", context)

def stock_rows(site):
    since = timezone.now() - timedelta(days=30)
    sold = dict(OrderItem.objects.filter(order__created__gte=since, order__deleted_at__isnull=True).exclude(order__status__in=CLOSED)
                .values("product").annotate(n=Sum("quantity")).values_list("product", "n"))
    rows = []
    for p in Product.objects.all().order_by("name"):
        n = sold.get(p.pk, 0)
        per_day = n / 30
        left = round(p.stock / per_day) if per_day else None
        rows.append({"p": p, "sold": n, "left": left,
                     "reorder": max(0, math.ceil(per_day * (30 + site.supplier_lead_days)) - p.stock) if n else 0,
                     "out": p.stock == 0 or p.stock_out, "low": 0 < p.stock <= site.low_stock_threshold,
                     "need": left is not None and left <= site.supplier_lead_days, "dead": p.stock > 0 and n == 0})
    return rows

@login_required
@permission_required("shop.view_product", raise_exception=True)
def stock_report(request):
    site = site_settings()
    rows = stock_rows(site)
    tab = request.GET.get("tab", "all")
    keys = {"out": "out", "low": "low", "reorder": "need", "dead": "dead"}
    if tab == "best":
        shown = sorted((r for r in rows if r["sold"]), key=lambda r: -r["sold"])[:10]
    elif tab in keys:
        shown = [r for r in rows if r[keys[tab]]]
    else:
        shown = rows
    tiles = [("স্টকের মূল্য (বিক্রয়মূল্যে)", "৳" + str(sum(r["p"].stock * r["p"].current_price for r in rows))), ("স্টক শেষ", sum(r["out"] for r in rows)),
             ("কম স্টক", sum(r["low"] for r in rows)), ("অর্ডার দেওয়ার সময়", sum(r["need"] for r in rows)), ("অচল (৩০ দিনে বিক্রি নেই)", sum(r["dead"] for r in rows))]
    return render(request, "stock.html", {"rows": shown, "tiles": tiles, "tab": tab, "lead": site.supplier_lead_days, "admin_url": settings.ADMIN_URL})

def search_suggest(request):
    q = request.GET.get("q", "").strip()
    if len(q) < 2:
        return JsonResponse({"items": []})
    english = lang(request) == "en"
    items = [{"name": (p.name_en if english and p.name_en else p.name), "price": p.current_price, "old": p.price if p.on_sale else None,
              "image": p.image.url if p.image else "", "url": reverse("product", args=[p.pk])}
             for p in search(live(), q)[:6]]
    return JsonResponse({"items": items})

def landing(request, slug):
    page = get_object_or_404(LandingPage.objects.select_related("product"), slug=slug, active=True)
    product = get_object_or_404(live(), pk=page.product_id)
    errors = []
    if request.method == "POST":
        site = site_settings()
        name = request.POST.get("name", "").strip()[:100]
        phone = norm_phone(request.POST.get("phone", ""))
        address = request.POST.get("address", "").strip()[:500]
        vid = num(request.POST.get("variant", ""))
        qty = max(1, min(num(request.POST.get("qty", "1")) or 1, 5))
        if not name: errors.append(tr(request, "আপনার নাম লিখুন।", "Enter your name."))
        if not re.match(r"^01[3-9]\d{8}$", phone): errors.append(tr(request, "সঠিক মোবাইল নম্বর দিন।", "Enter a valid mobile number."))
        if not address: errors.append(tr(request, "পুরো ঠিকানা লিখুন।", "Enter your full address."))
        if product.variants.exists() and not product.variants.filter(pk=vid).exists(): errors.append(tr(request, "রং বা সাইজ বেছে নিন।", "Choose an option."))
        if not errors:
            blocked = order_guard(request, phone, site)
            if blocked: errors.append(blocked)
        if not errors:
            risky = site.auto_hold_risky and phone_stats(phone)["verdict"] == "risky"
            try:
                order = place_order(site, name=name, phone=phone, district=request.POST.get("district", "")[:60], area=request.POST.get("area", "")[:80], address=address,
                                    lines=[{"pid": product.pk, "vid": vid or None, "name": product.name, "qty": qty}], status="Hold" if risky else "Pending", ip=client_ip(request))
            except ValueError as problem:
                errors.append(str(problem))
            else:
                IncompleteOrder.objects.filter(phone=phone).delete()
                telegram.order_placed(order)
                return render(request, "track.html", {"order": order, "placed": True})
    return render(request, "landing.html", {"page": page, "p": product, "errors": errors, "posted": request.POST,
                                            "reviews": product.reviews.filter(approved=True)[:6], "page_pixel": page.pixel_id})

def ads_page(request, slug):
    page = get_object_or_404(AdsPage, slug=slug, active=True)
    cats = page.categories.all()
    products = live().filter(Q(pk__in=page.products.values("pk")) | Q(category__in=cats) | Q(category__parent__in=cats)).distinct()[:60]
    return render(request, "ads.html", {"page": page, "products": products})

@login_required
def backup_download(request, pk):
    if not request.user.is_superuser:
        raise Http404
    backup = get_object_or_404(Backup, pk=pk)
    response = HttpResponse(bytes(backup.data), content_type="application/gzip")
    response["Content-Disposition"] = f'attachment; filename="sarpshop-{backup.created:%Y%m%d-%H%M}.json.gz"'
    return response

@login_required
def guide(request):
    if not request.user.is_staff:
        raise Http404
    return render(request, "guide.html", {**admin.site.each_context(request), "title": "Guide"})
