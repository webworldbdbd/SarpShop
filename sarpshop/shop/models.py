from django.conf import settings
from django.utils import timezone
from django.core.validators import FileExtensionValidator, RegexValidator
from django.core.mail import send_mail
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import F, Sum
STATUSES = [(s, s) for s in ("Pending", "Confirmed", "Processing", "Ready for Shipment", "Shipped", "Out for Delivery", "Delivered", "Cancelled", "Returned", "Refunded")]
CLOSED = ("Cancelled", "Returned", "Refunded")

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
    title = models.CharField("Title / headline", max_length=200, blank=True)
    short_description = models.CharField(max_length=300, blank=True)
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
    published = models.BooleanField(default=True)
    @property
    def current_price(self): return self.sale_price if self.on_sale else self.price
    sale_ends = models.DateTimeField("Flash sale ends (blank = no end)", null=True, blank=True)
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

class Order(models.Model):
    courier = models.ForeignKey(Courier, models.SET_NULL, null=True, blank=True)
    tracking_number = models.CharField(max_length=60, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, models.SET_NULL, null=True, blank=True, editable=False)
    payment = models.CharField(max_length=30, default="COD")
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
        old = Order.objects.select_for_update().filter(pk=self.pk).first()
        if old: self.restocked = old.restocked
        if self.status in ("Cancelled", "Returned") and not self.restocked and old:
            for i in self.items.all():
                Product.objects.filter(pk=i.product_id).update(stock=F("stock") + i.quantity)
                if i.variant_id: Variant.objects.filter(pk=i.variant_id).update(stock=F("stock") + i.quantity)
            self.restocked = True
        super().save(*args, **kwargs)
        if not old or old.status != self.status:
            self.history.create(status=self.status)
            if self.email:
                transaction.on_commit(lambda: send_mail(f"Order #{self.pk}: {self.status}", f"Your order #{self.pk} is now {self.status}. Total: BDT {self.total}", None, [self.email], fail_silently=True))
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
