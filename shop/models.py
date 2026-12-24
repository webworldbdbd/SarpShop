from django.conf import settings
from django.utils import timezone
from django.core.validators import FileExtensionValidator, RegexValidator
import re
from django.core.mail import send_mail
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import F, Sum
STATUSES = [(s, s) for s in ("Pending", "Hold", "Confirmed", "Processing", "Ready for Shipment", "Shipped", "Out for Delivery", "Delivered", "Cancelled", "Returned", "Refunded")]
CLOSED = ("Cancelled", "Returned", "Refunded")
STATUS_TEXT = {
    "Pending": ("অর্ডার পেয়েছি, কনফার্মের অপেক্ষায়", "Order received, waiting for confirmation"),
    "Hold": ("যাচাই চলছে, একটু অপেক্ষা করুন", "On hold, being verified"),
    "Confirmed": ("কনফার্ম হয়েছে", "Confirmed"),
    "Processing": ("প্রস্তুত করা হচ্ছে", "Being prepared"),
    "Ready for Shipment": ("পাঠানোর জন্য প্রস্তুত", "Ready to ship"),
    "Shipped": ("কুরিয়ারে পাঠানো হয়েছে", "Shipped"),
    "Out for Delivery": ("ডেলিভারির পথে", "Out for delivery"),
    "Delivered": ("পৌঁছে গেছে", "Delivered"),
    "Cancelled": ("বাতিল করা হয়েছে", "Cancelled"),
    "Returned": ("ফেরত এসেছে", "Returned"),
    "Refunded": ("টাকা ফেরত দেওয়া হয়েছে", "Refunded"),
}

CHAT = RegexValidator(r"^-?\d{5,20}$", "Use the numeric chat ID")
GA = RegexValidator(r"^G-[A-Z0-9]{4,15}$", "Use a Google Analytics ID like G-XXXXXXXXXX")
PIXEL = RegexValidator(r"^\d{8,20}$", "Use the numeric Meta Pixel ID")
VERIFY = RegexValidator(r"^[A-Za-z0-9_-]{20,100}$", "Paste only the verification code")
HEX = RegexValidator(r"^#[0-9a-fA-F]{6}$", "Use a color like #14243A")

def small_video(f):
    if f.size > 50 * 1024 * 1024: raise ValidationError("Video must be under 50 MB.")

class SiteSettings(models.Model):
    logo = models.ImageField(upload_to="site/", blank=True, help_text="Square PNG, 512 x 512 px. Also used as the app icon.")
    favicon = models.ImageField(upload_to="site/", blank=True)
    main_color = models.CharField(max_length=7, default="#14243A", validators=[HEX])
    accent_color = models.CharField(max_length=7, default="#F97316", validators=[HEX])
    about = models.TextField("Footer description", blank=True)
    ga_id = models.CharField("Google Analytics ID", max_length=20, blank=True, validators=[GA])
    pixel_id = models.CharField("Meta Pixel ID", max_length=20, blank=True, validators=[PIXEL])
    search_console = models.CharField("Google Search Console verification code", max_length=100, blank=True, validators=[VERIFY])
    protect_orders = models.BooleanField("Fake-order protection (limit orders per internet connection)", default=True)
    max_orders_per_hour = models.PositiveIntegerField("Max orders per hour from one internet connection", default=2)
    auto_hold_risky = models.BooleanField("Put orders from risky customers on Hold automatically", default=False)
    profit_estimates = models.BooleanField("Use the costs below to estimate profit on every order", default=True)
    packaging_cost = models.PositiveIntegerField("Packaging cost per order", default=0)
    courier_cost_inside = models.PositiveIntegerField("Courier cost per order (Kushtia)", default=0)
    courier_cost_outside = models.PositiveIntegerField("Courier cost per order (outside Kushtia)", default=0)
    payment_fee_percent = models.DecimalField("COD / bKash fee (% of order total)", max_digits=4, decimal_places=2, default=0)
    telegram_on = models.BooleanField("Send order alerts to Telegram", default=False)
    telegram_token = models.CharField("Telegram bot token", max_length=100, blank=True)
    telegram_chat_id = models.CharField("Telegram chat ID", max_length=21, blank=True, validators=[CHAT])
    tg_new_order = models.BooleanField("Alert: new order", default=True)
    tg_manual_payment = models.BooleanField("Alert: bKash / Nagad payment submitted", default=True)
    tg_cancelled = models.BooleanField("Alert: order cancelled", default=True)
    supplier_lead_days = models.PositiveIntegerField("Days a new stock order takes to arrive", default=7)
    low_stock_threshold = models.PositiveIntegerField("Show as low stock at or below this many pieces", default=5)
    max_managers = models.PositiveIntegerField("Most managers allowed", default=3)
    max_staff = models.PositiveIntegerField("Most staff allowed (all roles except Manager and Guest Admin)", default=5)
    max_guests = models.PositiveIntegerField("Most guest admins allowed", default=2)
    maintenance = models.BooleanField("Maintenance mode", default=False)
    name = models.CharField(max_length=60, default="SarpShop")
    tagline = models.CharField(max_length=120, default="Everything You Need, One Shop.")
    announcement = models.CharField(max_length=160, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    delivery_kushtia = models.PositiveIntegerField(default=100)
    delivery_outside = models.PositiveIntegerField(default=160)
    def __str__(self): return self.name

class Category(models.Model):
    parent = models.ForeignKey("self", models.PROTECT, null=True, blank=True, related_name="children", limit_choices_to={"parent": None}, verbose_name="Main category (for a sub-category)")
    def clean(self):
        if self.parent_id and (self.parent_id == self.pk or (self.pk and self.children.exists())):
            raise ValidationError("A main category with sub-categories cannot become a sub-category.")
    image = models.ImageField(upload_to="categories/", blank=True)
    name = models.CharField(max_length=80, unique=True)
    active = models.BooleanField(default=True)
    def __str__(self): return self.name

class Brand(models.Model):
    name = models.CharField(max_length=80, unique=True)
    def __str__(self): return self.name

class Product(models.Model):
    name_en = models.CharField("Name in English (optional)", max_length=150, blank=True)
    title = models.CharField("Title / headline", max_length=200, blank=True)
    short_description = models.CharField(max_length=300, blank=True)
    meta_title = models.CharField("SEO title", max_length=70, blank=True)
    meta_description = models.CharField("SEO description", max_length=160, blank=True)
    publish_at = models.DateTimeField("Show on the website from (blank = now)", null=True, blank=True)
    brand = models.ForeignKey(Brand, models.SET_NULL, null=True, blank=True)
    category = models.ForeignKey(Category, models.PROTECT)
    name = models.CharField(max_length=150)
    sku = models.CharField(max_length=40, unique=True)
    description = models.TextField(blank=True)
    image = models.ImageField(upload_to="products/", blank=True)
    price = models.PositiveIntegerField()
    sale_price = models.PositiveIntegerField(null=True, blank=True)
    cost = models.PositiveIntegerField(default=0)
    stock = models.PositiveIntegerField(default=0)
    stock_out = models.BooleanField("Mark as out of stock (keeps the quantity)", default=False)
    published = models.BooleanField(default=True)
    @property
    def current_price(self): return self.sale_price if self.on_sale else self.price
    sale_ends = models.DateTimeField("Flash sale ends (blank = no end)", null=True, blank=True)
    @property
    def available(self):
        return 0 if self.stock_out else self.stock
    @property
    def off(self):
        return (self.price - self.sale_price) * 100 // self.price if self.on_sale and self.price > self.sale_price else 0
    @property
    def on_sale(self):
        return self.sale_price is not None and (not self.sale_ends or self.sale_ends > timezone.now())
    def __str__(self): return self.name

class Variant(models.Model):
    product = models.ForeignKey(Product, models.CASCADE, related_name="variants")
    name = models.CharField("Color / size", max_length=80)
    stock = models.PositiveIntegerField(default=0)
    def sync(self):
        total = Variant.objects.filter(product_id=self.product_id).aggregate(s=Sum("stock"))["s"] or 0
        Product.objects.filter(pk=self.product_id).update(stock=total)
    def save(self, *a, **k):
        super().save(*a, **k)
        self.sync()
    def delete(self, *a, **k):
        result = super().delete(*a, **k)
        self.sync()
        return result
    def __str__(self): return f"{self.product}: {self.name}"

class Courier(models.Model):
    name = models.CharField(max_length=60, unique=True)
    website = models.URLField(blank=True)
    def __str__(self): return self.name

class ActiveOrders(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class Order(models.Model):
    courier = models.ForeignKey(Courier, models.SET_NULL, null=True, blank=True)
    tracking_number = models.CharField(max_length=60, blank=True)
    actual_courier_cost = models.PositiveIntegerField("Actual courier cost (blank = use estimate)", null=True, blank=True)
    actual_packaging_cost = models.PositiveIntegerField("Actual packaging cost (blank = use estimate)", null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True, editable=False)
    trash_restocked = models.BooleanField(default=False, editable=False)
    objects = ActiveOrders()
    all_objects = models.Manager()

    class Meta:
        permissions = [("view_profit", "Can see profit and costs")]
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, models.SET_NULL, null=True, blank=True, related_name="assigned_orders", limit_choices_to={"is_staff": True}, verbose_name="Assigned to (staff)")
    internal_note = models.TextField("Internal note (never shown to the customer)", blank=True)
    public_note = models.CharField("Message to customer (shown on tracking)", max_length=200, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, models.SET_NULL, null=True, blank=True, editable=False)
    ip = models.GenericIPAddressField(null=True, blank=True, editable=False)
    payment = models.CharField(max_length=30, default="COD")
    payer_number = models.CharField("Number the money was sent from", max_length=20, blank=True)
    division = models.CharField(max_length=60, blank=True)
    union = models.CharField("Union / ward", max_length=80, blank=True)
    trx_id = models.CharField("Transaction ID", max_length=30, blank=True)
    paid = models.BooleanField("Payment verified", default=False)
    discount = models.PositiveIntegerField(default=0)
    name = models.CharField("Full name", max_length=100)
    phone = models.CharField(max_length=14)
    email = models.EmailField("Email (optional)", blank=True)
    district = models.CharField(max_length=60)
    area = models.CharField("Upazila / area", max_length=80)
    address = models.TextField()
    note = models.CharField("Delivery instructions", max_length=200, blank=True)
    delivery = models.PositiveIntegerField(default=0)
    total = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=20, choices=STATUSES, default="Pending")
    restocked = models.BooleanField(default=False, editable=False)
    created = models.DateTimeField(auto_now_add=True)
    def clean(self):
        if self.restocked and self.status not in CLOSED:
            raise ValidationError("Stock was already returned. Create a new order instead.")
    @transaction.atomic
    def save(self, *args, **kwargs):
        old = Order.all_objects.select_for_update().filter(pk=self.pk).first()
        if old: self.restocked = old.restocked
        if self.status in ("Cancelled", "Returned") and not self.restocked and old:
            for i in self.items.all():
                Product.objects.filter(pk=i.product_id).update(stock=F("stock") + i.quantity)
                if i.variant_id: Variant.objects.filter(pk=i.variant_id).update(stock=F("stock") + i.quantity)
            self.restocked = True
        super().save(*args, **kwargs)
        if not old or old.status != self.status:
            self.history.create(status=self.status)
            if old and self.status == "Cancelled":
                from . import telegram
                transaction.on_commit(lambda: telegram.order_cancelled(self))
            if self.email:
                transaction.on_commit(self._notify)
    def profit(self, site=None):
        site = site or SiteSettings.objects.first() or SiteSettings()
        items = list(self.items.all())
        price = sum(i.price * i.quantity for i in items)
        cost = sum(i.cost * i.quantity for i in items)
        inside = self.district.strip().lower() in ("kushtia", "কুষ্টিয়া")
        estimate = site.profit_estimates
        courier = self.actual_courier_cost if self.actual_courier_cost is not None else ((site.courier_cost_inside if inside else site.courier_cost_outside) if estimate else 0)
        packaging = self.actual_packaging_cost if self.actual_packaging_cost is not None else (site.packaging_cost if estimate else 0)
        fee = round(self.total * site.payment_fee_percent / 100) if estimate else 0
        return {"price": price, "cost": cost, "discount": self.discount, "delivery": self.delivery, "courier": courier,
                "packaging": packaging, "fee": fee, "profit": price - cost - self.discount + self.delivery - courier - packaging - fee}

    def _notify(self):
        template = EmailTemplate.objects.filter(status=self.status, active=True).first()
        bn, en = STATUS_TEXT[self.status]
        values = {"{order}": str(self.pk), "{name}": self.name, "{status}": f"{bn} / {en}", "{total}": str(self.total), "{note}": self.public_note}
        subject = template.subject if template else f"Order #{self.pk}: {en}"
        body = template.body if template else f"আপনার অর্ডার #{self.pk}: {bn}\nYour order #{self.pk}: {en}\n{self.public_note}\nTotal / মোট: BDT {self.total}"
        for key, value in values.items():
            subject, body = subject.replace(key, value), body.replace(key, value)
        send_mail(subject, body, None, [self.email], fail_silently=True)
    def __str__(self): return f"Order #{self.pk}"

class OrderItem(models.Model):
    order = models.ForeignKey(Order, models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, models.PROTECT)
    variant = models.ForeignKey(Variant, models.PROTECT, null=True, blank=True)
    quantity = models.PositiveIntegerField()
    price = models.PositiveIntegerField()
    cost = models.PositiveIntegerField(default=0)

class StatusHistory(models.Model):
    order = models.ForeignKey(Order, models.CASCADE, related_name="history")
    status = models.CharField(max_length=20)
    at = models.DateTimeField(auto_now_add=True)

class Wishlist(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE)
    product = models.ForeignKey(Product, models.CASCADE)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "product"], name="one_wish")]

class Coupon(models.Model):
    code = models.CharField(max_length=20, unique=True)
    percent = models.PositiveIntegerField(help_text="1-100")
    min_order = models.PositiveIntegerField(default=0)
    expires = models.DateField()
    limit = models.PositiveIntegerField(default=100)
    used = models.PositiveIntegerField(default=0, editable=False)
    def clean(self):
        if not 1 <= (self.percent or 0) <= 100: raise ValidationError("Percent must be 1-100.")
        self.code = self.code.upper()
    def __str__(self): return self.code

class Supplier(models.Model):
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=20, blank=True)
    def __str__(self): return self.name

class Purchase(models.Model):
    supplier = models.ForeignKey(Supplier, models.PROTECT)
    product = models.ForeignKey(Product, models.PROTECT)
    variant = models.ForeignKey(Variant, models.PROTECT, null=True, blank=True)
    quantity = models.PositiveIntegerField()
    unit_cost = models.PositiveIntegerField()
    paid = models.PositiveIntegerField(default=0)
    date = models.DateField(auto_now_add=True)
    def clean(self):
        if self.pk or not self.product_id: return
        if self.variant and self.variant.product_id != self.product_id:
            raise ValidationError("This variant belongs to another product.")
        if not self.variant and self.product.variants.exists():
            raise ValidationError("Choose a variant.")
    @transaction.atomic
    def save(self, *args, **kwargs):
        if not self.pk:
            if self.variant_id: Variant.objects.filter(pk=self.variant_id).update(stock=F("stock") + self.quantity)
            Product.objects.filter(pk=self.product_id).update(stock=F("stock") + self.quantity, cost=self.unit_cost)
        super().save(*args, **kwargs)

class Expense(models.Model):
    kind = models.CharField(max_length=20, choices=[(k, k) for k in ("Courier", "Packaging", "Marketing", "Refund", "Other")])
    amount = models.PositiveIntegerField()
    note = models.CharField(max_length=150, blank=True)
    date = models.DateField(auto_now_add=True)

class Review(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE)
    product = models.ForeignKey(Product, models.CASCADE, related_name="reviews")
    rating = models.PositiveSmallIntegerField(choices=[(i, "★" * i) for i in range(5, 0, -1)])
    text = models.CharField(max_length=500)
    approved = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "product"], name="one_review")]

class Page(models.Model):
    title = models.CharField(max_length=100)
    slug = models.SlugField(unique=True, help_text="about, contact, faq, privacy, terms, returns, shipping")
    body = models.TextField()
    def __str__(self): return self.title

class DeliveryZone(models.Model):
    district = models.CharField(max_length=60)
    area = models.CharField("Upazila (blank = whole district)", max_length=80, blank=True)
    charge = models.PositiveIntegerField()
    free_over = models.PositiveIntegerField("Free delivery from amount", null=True, blank=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["district", "area"], name="one_zone")]
    def __str__(self): return f"{self.district} {self.area}".strip()

class ReturnRequest(models.Model):
    order = models.OneToOneField(Order, models.PROTECT)
    reason = models.CharField(max_length=300)
    state = models.CharField(max_length=10, default="Requested", choices=[(s, s) for s in ("Requested", "Approved", "Rejected")])
    created = models.DateTimeField(auto_now_add=True)
    def __str__(self): return f"Return for order #{self.order_id}"

class Refund(models.Model):
    order = models.ForeignKey(Order, models.PROTECT, related_name="refunds")
    amount = models.PositiveIntegerField()
    method = models.CharField(max_length=10, choices=[(s, s) for s in ("bKash", "Nagad", "Rocket", "Cash")])
    trx_id = models.CharField("Transaction ID / reference", max_length=30)
    date = models.DateField(auto_now_add=True)
    def clean(self):
        if not self.order_id or self.amount is None: return
        done = Refund.objects.filter(order_id=self.order_id).exclude(pk=self.pk).aggregate(s=Sum("amount"))["s"] or 0
        if done + self.amount > self.order.total:
            raise ValidationError("Refunds cannot exceed the order total.")

class StaffAccess(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, models.CASCADE, related_name="access")
    expires = models.DateTimeField(help_text="Login stops after this time (Guest Admin).")
    def __str__(self): return str(self.user)

class Banner(models.Model):
    title = models.CharField(max_length=100)
    image = models.ImageField(upload_to="banners/", help_text="Size: 1600 x 600 pixels (8:3), JPG or PNG")
    link = models.CharField(max_length=200, default="/")
    order = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)
    def __str__(self): return self.title

class SocialLink(models.Model):
    name = models.CharField(max_length=40)
    url = models.URLField()
    order = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)
    def __str__(self): return self.name

class Profile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, models.CASCADE)
    name = models.CharField("Full name", max_length=100, blank=True)
    phone = models.CharField(max_length=14, blank=True)
    district = models.CharField(max_length=60, blank=True)
    area = models.CharField("Upazila / area", max_length=80, blank=True)
    address = models.TextField(blank=True)

class Subscriber(models.Model):
    email = models.EmailField(unique=True)
    active = models.BooleanField(default=True)
    created = models.DateTimeField(auto_now_add=True)
    def __str__(self): return self.email

class ContactMessage(models.Model):
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=14)
    message = models.TextField(max_length=1000)
    handled = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)
    def __str__(self): return f"{self.name} ({self.phone})"

class ProductImage(models.Model):
    product = models.ForeignKey(Product, models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="products/")

class ProductVideo(models.Model):
    product = models.ForeignKey(Product, models.CASCADE, related_name="videos")
    video = models.FileField(upload_to="videos/", validators=[FileExtensionValidator(["mp4", "webm"]), small_video])

class Contact(models.Model):
    kind = models.CharField(max_length=10, choices=[(x, x) for x in ("Phone", "WhatsApp", "Email", "Address")])
    label = models.CharField(max_length=60, blank=True)
    value = models.CharField(max_length=200)
    order = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)
    def __str__(self): return f"{self.kind}: {self.value}"

class MenuLink(models.Model):
    name = models.CharField(max_length=40)
    url = models.CharField(max_length=300, help_text="https://... or /page/about/")
    place = models.CharField(max_length=6, default="header", choices=[("header", "Header"), ("footer", "Footer")])
    order = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)
    def clean(self):
        if not self.url.startswith(("https://", "http://", "/")): raise ValidationError("Link must start with https:// or /")
    def __str__(self): return self.name

class PaymentMethod(models.Model):
    name = models.CharField(max_length=30, unique=True, help_text="bKash, Nagad, Rocket, Upay...")
    number = models.CharField("Account number", max_length=40)
    instructions = models.TextField(blank=True, help_text="Steps shown to the customer")
    order = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)
    def __str__(self): return self.name

class Location(models.Model):
    """Division > District > Upazila > Union."""
    parent = models.ForeignKey("self", models.CASCADE, null=True, blank=True)
    name = models.CharField(max_length=80)
    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["parent", "name"], name="one_location")]
    def __str__(self): return f"{self.parent.name} > {self.name}" if self.parent else self.name

class HomeSection(models.Model):
    KEYS = [("slider", "Hero banner slider"), ("trust", "Service strip"), ("categories", "Categories"), ("flash", "Special offers / flash sale"), ("new", "New arrivals"), ("best", "Best sellers"), ("products", "All products with filters")]
    key = models.CharField(max_length=12, choices=KEYS, unique=True)
    title = models.CharField(max_length=80, blank=True)
    order = models.PositiveIntegerField(default=0)
    limit = models.PositiveIntegerField("Products to show", default=8)
    active = models.BooleanField(default=True)
    def __str__(self): return self.get_key_display()

class SavedCart(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, models.CASCADE)
    data = models.JSONField(default=dict)

from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

@receiver(user_logged_in)
def restore_cart(sender, request, user, **kwargs):
    if request is None:
        return
    saved = SavedCart.objects.filter(user=user).first()
    if saved:
        request.session["cart"] = {**saved.data, **request.session.get("cart", {})}

class LoginLog(models.Model):
    username = models.CharField(max_length=150)
    ok = models.BooleanField()
    ip = models.GenericIPAddressField(null=True, blank=True)
    at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ["-at"]

from django.contrib.auth.signals import user_login_failed

def _ip(request):
    return request.META.get("REMOTE_ADDR") if request else None

@receiver(user_logged_in)
def log_login(sender, request, user, **kwargs):
    LoginLog.objects.create(username=user.get_username(), ok=True, ip=_ip(request))

@receiver(user_login_failed)
def log_failed_login(sender, credentials, request=None, **kwargs):
    LoginLog.objects.create(username=str(credentials.get("username", ""))[:150], ok=False, ip=_ip(request))

class EmailTemplate(models.Model):
    status = models.CharField(max_length=20, choices=STATUSES, unique=True)
    subject = models.CharField(max_length=120)
    body = models.TextField(help_text="You can use: {order} {name} {status} {total} {note}")
    active = models.BooleanField(default=True)
    def __str__(self): return self.status

class SavedAddress(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="addresses")
    label = models.CharField("Name this address (Home, Office...)", max_length=40)
    name = models.CharField("Full name", max_length=100)
    phone = models.CharField(max_length=14)
    division = models.CharField(max_length=60, blank=True)
    district = models.CharField(max_length=60)
    area = models.CharField("Upazila / area", max_length=80)
    union = models.CharField("Union / ward", max_length=80, blank=True)
    address = models.TextField()
    def __str__(self): return self.label

class Campaign(models.Model):
    subject = models.CharField(max_length=120)
    body = models.TextField(help_text="Sent to every active subscriber. An unsubscribe link is added automatically.")
    sent_at = models.DateTimeField(null=True, blank=True, editable=False)
    sent_count = models.PositiveIntegerField(default=0, editable=False)
    def __str__(self): return self.subject

class BlockedNumber(models.Model):
    phone = models.CharField(max_length=20, unique=True, help_text="Orders from this number are refused")
    reason = models.CharField(max_length=150, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    def save(self, *args, **kwargs):
        import re
        self.phone = re.sub(r"\D", "", self.phone)[-11:]
        super().save(*args, **kwargs)
    def __str__(self): return self.phone

class IncompleteOrder(models.Model):
    """A visitor who typed a phone number at checkout but did not order."""
    phone = models.CharField(max_length=11, db_index=True)
    name = models.CharField(max_length=100, blank=True)
    district = models.CharField(max_length=60, blank=True)
    area = models.CharField(max_length=80, blank=True)
    address = models.CharField(max_length=300, blank=True)
    cart = models.JSONField(default=list)
    total = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=10, default="New", choices=[("New", "New"), ("Contacted", "Contacted")])
    note = models.CharField(max_length=200, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)
    def __str__(self): return self.phone

class TrashManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=False)


class TrashedOrder(Order):
    """Orders moved to trash. They can be restored for 30 days."""
    objects = TrashManager()

    class Meta:
        proxy = True
        verbose_name = "Trashed order"

class SearchWord(models.Model):
    word = models.CharField(max_length=40, unique=True, help_text="What customers type, e.g. ghori")
    meaning = models.CharField(max_length=300, help_text="Words to look for, separated by commas, e.g. ঘড়ি, watch, clock")
    def save(self, *args, **kwargs):
        self.word = self.word.strip().lower()
        super().save(*args, **kwargs)
    def __str__(self): return self.word

class SearchMiss(models.Model):
    query = models.CharField(max_length=100, unique=True)
    count = models.PositiveIntegerField(default=1)
    last_seen = models.DateTimeField(auto_now=True)
    class Meta:
        ordering = ["-count", "-last_seen"]
    def __str__(self): return self.query

class LandingPage(models.Model):
    slug = models.SlugField(unique=True, help_text="The page address will be /lp/your-slug/")
    product = models.ForeignKey(Product, models.PROTECT)
    headline = models.CharField(max_length=150, blank=True, help_text="Blank = product name")
    subheadline = models.TextField(blank=True)
    offer_badge = models.CharField(max_length=60, blank=True, help_text="e.g. Eid offer: 40% off")
    button_text = models.CharField(max_length=40, default="অর্ডার করুন")
    show_points = models.BooleanField("Show benefits", default=True)
    points = models.TextField("Benefits (one per line)", blank=True)
    show_video = models.BooleanField("Show video", default=True)
    video_url = models.URLField("YouTube video link", blank=True)
    show_reviews = models.BooleanField("Show customer reviews", default=True)
    show_faq = models.BooleanField("Show questions and answers", default=True)
    faq = models.TextField("Questions and answers (one per line: Question | Answer)", blank=True)
    pixel_id = models.CharField("Extra Meta Pixel ID for this page only", max_length=20, blank=True, validators=[PIXEL])
    active = models.BooleanField(default=True)

    @property
    def embed_url(self):
        match = re.search(r"(?:youtu\.be/|youtube\.com/(?:watch\?v=|embed/|shorts/))([A-Za-z0-9_-]{11})", self.video_url or "")
        return f"https://www.youtube-nocookie.com/embed/{match.group(1)}" if match else ""

    @property
    def point_list(self):
        return [line.strip() for line in self.points.splitlines() if line.strip()]

    @property
    def faq_list(self):
        pairs = (line.split("|", 1) for line in self.faq.splitlines() if "|" in line)
        return [(q.strip(), a.strip()) for q, a in pairs if q.strip() and a.strip()]

    def clean(self):
        if self.video_url and not self.embed_url:
            raise ValidationError("Use a normal YouTube link (youtube.com/watch?v=... or youtu.be/...).")

    def __str__(self): return self.slug


class AdsPage(models.Model):
    slug = models.SlugField(unique=True, help_text="The page address will be /ads/your-slug/")
    title = models.CharField(max_length=120)
    categories = models.ManyToManyField(Category, blank=True)
    products = models.ManyToManyField(Product, blank=True)
    active = models.BooleanField(default=True)
    def __str__(self): return self.slug

class Backup(models.Model):
    created = models.DateTimeField(auto_now_add=True)
    note = models.CharField(max_length=100, blank=True)
    data = models.BinaryField(editable=False, default=b"")
    size = models.PositiveIntegerField(default=0, editable=False)
    class Meta:
        ordering = ["-created"]
    def __str__(self): return f"Backup {self.created:%Y-%m-%d %H:%M}"

class Redirect(models.Model):
    old_path = models.CharField(max_length=300, unique=True, help_text="e.g. /product-category/baby-kids/")
    new_path = models.CharField(max_length=300, help_text="e.g. /?c=3 or https://...")
    def clean(self):
        if not self.old_path.startswith("/") or not self.new_path.startswith(("/", "http://", "https://")):
            raise ValidationError("The old address must start with / and the new one with / or https://")
        if self.old_path == self.new_path:
            raise ValidationError("The old and new address are the same.")
    def __str__(self): return f"{self.old_path} → {self.new_path}"
