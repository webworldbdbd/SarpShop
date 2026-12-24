import re
from django import forms
from django.contrib import admin
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from .models import *
admin.site.site_header = "SarpShop Admin"

class Variants(admin.TabularInline):
    model, extra = Variant, 0

@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "sku", "category", "price", "sale_price", "stock", "stock_out", "published")
    list_filter = ("category", "published")
    search_fields = ("name", "name_en", "sku")
    inlines = [Variants]
    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        v = form.instance.variants.first()
        if v: v.sync()

class Items(admin.TabularInline):
    model, extra, can_delete = OrderItem, 0, False
    readonly_fields = ("product", "variant", "quantity", "price")
    exclude = ("cost",)
    def has_add_permission(self, *a): return False

class History(Items):
    model = StatusHistory
    readonly_fields = ("status", "at")
    exclude = ()

@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "phone", "district", "total", "payment", "trx_id", "paid", "status", "history_check", "created", "invoice")
    list_filter = ("status", "assigned_to", "created")
    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return [f for f in fields if f != "profit_summary" or request.user.has_perm("shop.view_profit")]

    @admin.display(description="Profit on this order")
    def profit_summary(self, obj):
        if not obj.pk:
            return "-"
        p = obj.profit()
        rows = [("Product price", p["price"]), ("Product cost", -p["cost"]), ("Discount", -p["discount"]), ("Delivery charge (customer)", p["delivery"]),
                ("Courier cost", -p["courier"]), ("Packaging", -p["packaging"]), ("COD / bKash fee", -p["fee"])]
        lines = "".join(f"<div>{label}: <b>৳{value}</b></div>" for label, value in rows)
        color = "#16a34a" if p["profit"] >= 0 else "#dc2626"
        return format_html('{}<div style="margin-top:6px;font-size:16px">Profit: <b style="color:{}">৳{}</b></div>', mark_safe(lines), color, p["profit"])

    @admin.display(description="Customer history (this site only)")
    def history_check(self, obj):
        from .security import phone_stats
        st = phone_stats(obj.phone)
        text, color = {
            "new": ("নতুন গ্রাহক", "#2563eb"), "running": (f"আগের {st['total']}টি অর্ডার চলমান", "#2563eb"),
            "safe": (f"নিরাপদ: {st['rate']}% সফল", "#16a34a"), "caution": (f"সাবধান: {st['rate']}% সফল", "#d97706"),
            "risky": (f"ঝুঁকিপূর্ণ: {st['rate']}% সফল", "#dc2626"),
        }[st["verdict"]]
        return format_html('<b style="color:{}">{}</b> <small>(মোট {}, পৌঁছেছে {}, বাতিল/ফেরত {})</small>', color, text, st["total"], st["delivered"], st["bad"])
    def invoice(self, obj): return format_html('<a href="/invoice/{0}/">Invoice</a> | <a href="/label/{0}/">Label</a>', obj.pk)
    search_fields = ("id", "phone", "name")
    readonly_fields = ("delivery", "total", "discount", "payment", "trx_id", "history_check", "ip", "profit_summary", "payer_number")
    inlines = [Items, History]
    def has_add_permission(self, r): return False
    def has_delete_permission(self, r, obj=None): return False

admin.site.register([Brand, Category, SiteSettings, Coupon, Supplier, Expense])

@admin.register(Purchase)
class PurchaseAdmin(admin.ModelAdmin):
    list_display = ("date", "supplier", "product", "quantity", "unit_cost", "paid")
    def get_readonly_fields(self, r, obj=None): return ("supplier", "product", "variant", "quantity", "unit_cost") if obj else ()
    def has_delete_permission(self, r, obj=None): return False

@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("product", "user", "rating", "text", "approved")
    list_filter = ("approved",)
    list_editable = ("approved",)

admin.site.register(Page)

admin.site.register([Courier, DeliveryZone])

@admin.register(ReturnRequest)
class ReturnAdmin(admin.ModelAdmin):
    list_display = ("order", "reason", "state", "created")
    list_filter = ("state",)
    def get_readonly_fields(self, r, obj=None):
        if not obj: return ()
        return ("order", "reason", "state") if obj.state == "Approved" else ("order", "reason")
    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if obj.state == "Approved" and "state" in form.changed_data:
            order = obj.order
            order.status = "Returned"
            order.save()
    def has_delete_permission(self, r, obj=None): return False

@admin.register(Refund)
class RefundAdmin(admin.ModelAdmin):
    list_display = ("order", "amount", "method", "trx_id", "date")
    def has_change_permission(self, r, obj=None): return False
    def has_delete_permission(self, r, obj=None): return False

from django.contrib.admin.models import LogEntry
admin.site.register(StaffAccess)

@admin.register(LogEntry)
class AuditLog(admin.ModelAdmin):
    list_display = ("action_time", "user", "content_type", "object_repr", "action_flag")
    list_filter = ("action_flag", "user")
    def has_module_permission(self, r): return r.user.is_superuser
    def has_view_permission(self, r, obj=None): return r.user.is_superuser
    def has_add_permission(self, r): return False
    def has_change_permission(self, r, obj=None): return False
    def has_delete_permission(self, r, obj=None): return False

@admin.register(Banner, SocialLink)
class OrderedAdmin(admin.ModelAdmin):
    list_display = ("__str__", "order", "active")
    list_editable = ("order", "active")

import csv
from django.http import HttpResponse

def safe(value):
    text = str(value)  # stop spreadsheet formula injection
    return "'" + text if text.startswith(("=", "+", "-", "@")) else text

@admin.action(description="Download CSV", permissions=["change"])
def export_csv(modeladmin, request, queryset):
    fields = [f.name for f in queryset.model._meta.fields]
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{queryset.model._meta.model_name}.csv"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(fields)
    for obj in queryset:
        writer.writerow([safe(getattr(obj, f)) for f in fields])
    return response

admin.site.register(Subscriber)
for model in (Order, Product, Subscriber):
    model_admin = admin.site._registry[model]
    model_admin.actions = [*(model_admin.actions or []), export_csv]

@admin.register(ContactMessage)
class ContactAdmin(admin.ModelAdmin):
    list_display = ("name", "phone", "message", "handled", "created")
    list_editable = ("handled",)
    list_filter = ("handled",)

from datetime import timedelta
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserChangeForm
from django.contrib.auth.models import Group, User
from django.urls import reverse
from django.utils import timezone

admin.site.register([Contact, MenuLink], OrderedAdmin)

class Images(admin.TabularInline):
    model, extra = ProductImage, 1

class Videos(admin.TabularInline):
    model, extra = ProductVideo, 0

@admin.action(description="Mark as stock out", permissions=["change"])
def stock_out(modeladmin, request, queryset):
    queryset.update(stock_out=True)

@admin.action(description="Back in stock", permissions=["change"])
def back_in_stock(modeladmin, request, queryset):
    queryset.update(stock_out=False)

product_admin = admin.site._registry[Product]
product_admin.inlines = [Images, Videos, Variants]
product_admin.list_editable = ("price", "sale_price", "published", "stock_out")
product_admin.actions = [*product_admin.actions, stock_out, back_in_stock]

admin.site.unregister(Category)
@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "parent", "active")
    list_editable = ("active",)

admin.site.unregister(SiteSettings)
class SettingsForm(forms.ModelForm):
    telegram_token = forms.CharField(required=False, label="Telegram bot token", widget=forms.PasswordInput(render_value=False))
    clear_telegram_token = forms.BooleanField(required=False, label="Remove the saved Telegram token")

    class Meta:
        model = SiteSettings
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        saved = bool(self.instance and self.instance.telegram_token)
        self.fields["telegram_token"].help_text = ("✓ A token is saved and hidden. Leave blank to keep it, or type a new one to replace it." if saved
                                                    else "No token saved yet. Get one from @BotFather in Telegram.")

    def clean_telegram_token(self):
        token = (self.cleaned_data.get("telegram_token") or "").strip()
        if self.data.get("clear_telegram_token"):
            return ""
        if not token:
            return self.instance.telegram_token
        if not re.match(r"^\d{6,12}:[A-Za-z0-9_-]{30,50}$", token):
            raise forms.ValidationError("This does not look like a Telegram bot token.")
        return token


@admin.action(description="Send a test message to Telegram", permissions=["change"])
def send_test_telegram(modeladmin, request, queryset):
    from . import telegram
    conf = telegram.credentials(queryset.first())
    if not conf:
        return modeladmin.message_user(request, "Save a bot token and chat ID first.", "error")
    ok, reason = telegram._post(conf[0], {"chat_id": conf[1], "text": "✅ SarpShop: test message"})
    modeladmin.message_user(request, "Test message sent." if ok else f"Telegram refused: {reason}", "success" if ok else "error")


@admin.register(SiteSettings)
class SettingsAdmin(admin.ModelAdmin):
    form = SettingsForm
    actions = [send_test_telegram]
    def has_add_permission(self, r): return super().has_add_permission(r) and not SiteSettings.objects.exists()

class ProfileInline(admin.StackedInline):
    model, extra = Profile, 0

class AccessInline(admin.StackedInline):
    model, extra = StaffAccess, 0

def role_action(role):
    def run(modeladmin, request, queryset):
        group = Group.objects.filter(name=role).first()
        if not group:
            return modeladmin.message_user(request, "Run: python manage.py setup_roles", "error")
        for user in queryset.filter(is_superuser=False):
            problem = role_limit_error([role], user)
            if problem:
                modeladmin.message_user(request, f"{user.get_username()}: {problem}", "error")
                continue
            user.is_staff = True
            user.save(update_fields=["is_staff"])
            user.groups.set([group])
            StaffAccess.objects.filter(user=user).delete()
            if role == "Guest Admin":
                StaffAccess.objects.create(user=user, expires=timezone.now() + timedelta(days=7))
    run.__name__ = "make_" + role.lower().replace(" ", "_")
    return admin.action(description=f"Make {role}", permissions=["superuser"])(run)

@admin.action(description="Remove staff access", permissions=["superuser"])
def remove_staff(modeladmin, request, queryset):
    for user in queryset.filter(is_superuser=False):
        user.is_staff = False
        user.save(update_fields=["is_staff"])
        user.groups.clear()
        user.user_permissions.clear()

admin.site.unregister(User)
STAFF_ROLES = ("Order Manager", "Product Manager", "Inventory Manager", "Accountant", "Customer Support")

def role_limit_error(names, user=None):
    """Checks the manager / staff / guest limits from Site settings."""
    site = SiteSettings.objects.first() or SiteSettings()
    people = User.objects.filter(is_staff=True, is_superuser=False)
    if user is not None and user.pk:
        people = people.exclude(pk=user.pk)
    if "Manager" in names and people.filter(groups__name="Manager").distinct().count() >= site.max_managers:
        return f"Manager limit reached ({site.max_managers})."
    if "Guest Admin" in names and people.filter(groups__name="Guest Admin").distinct().count() >= site.max_guests:
        return f"Guest admin limit reached ({site.max_guests})."
    if any(n in STAFF_ROLES for n in names) and people.filter(groups__name__in=STAFF_ROLES).distinct().count() >= site.max_staff:
        return f"Staff limit reached ({site.max_staff})."
    return None


class AccountForm(UserChangeForm):
    def clean(self):
        data = super().clean()
        if data.get("is_staff") and data.get("groups") is not None:
            problem = role_limit_error([g.name for g in data["groups"]], self.instance)
            if problem:
                self.add_error("groups", problem)
        return data


@admin.register(User)
class AccountAdmin(UserAdmin):
    form = AccountForm
    def get_fieldsets(self, request, obj=None):
        # nobody can make another main admin from the panel
        return [(name, {**opts, "fields": tuple(f for f in opts.get("fields", ()) if f != "is_superuser")}) for name, opts in super().get_fieldsets(request, obj)]
    list_display = ("username", "email", "phone", "orders", "is_staff", "is_active", "date_joined")
    actions = [role_action(r) for r in ("Manager", "Order Manager", "Product Manager", "Inventory Manager", "Accountant", "Customer Support", "Guest Admin")] + [remove_staff]
    def has_superuser_permission(self, request): return request.user.is_superuser
    def get_inlines(self, request, obj): return [ProfileInline, AccessInline] if obj and request.user.is_superuser else []
    def phone(self, obj):
        p = Profile.objects.filter(user=obj).first()
        return p.phone if p else "-"
    def orders(self, obj):
        url = reverse("admin:shop_order_changelist")
        return format_html('<a href="{}?user__id__exact={}">{} orders</a>', url, obj.pk, Order.objects.filter(user=obj).count())

admin.site.register(PaymentMethod, OrderedAdmin)

@admin.register(Location)
class LocationAdmin(admin.ModelAdmin):
    list_display = ("name", "parent")
    search_fields = ("name",)
    autocomplete_fields = ("parent",)
    list_select_related = ("parent__parent",)

@admin.register(HomeSection)
class HomeSectionAdmin(admin.ModelAdmin):
    list_display = ("key", "title", "order", "limit", "active")
    list_editable = ("title", "order", "limit", "active")

def status_action(code, label):
    def run(modeladmin, request, queryset):
        done = 0
        for order in queryset:
            if order.status in CLOSED or order.status == code:
                continue
            order.status = code
            order.save()
            done += 1
        modeladmin.message_user(request, f"{done} order(s) set to {code}.")
    run.__name__ = "set_" + code.lower().replace(" ", "_")
    return admin.action(description=label, permissions=["change"])(run)

order_admin = admin.site._registry[Order]
order_admin.actions = [*order_admin.actions,
    status_action("Confirmed", "Confirm selected orders"),
    status_action("Processing", "Mark as preparing"),
    status_action("Shipped", "Mark as shipped (sent to courier)"),
    status_action("Delivered", "Mark as delivered (customer received)")]

@admin.register(LoginLog)
class LoginLogAdmin(admin.ModelAdmin):
    list_display = ("at", "username", "ok", "ip")
    list_filter = ("ok",)
    search_fields = ("username", "ip")
    def has_module_permission(self, r): return r.user.is_superuser
    def has_view_permission(self, r, obj=None): return r.user.is_superuser
    def has_add_permission(self, r): return False
    def has_change_permission(self, r, obj=None): return False
    def has_delete_permission(self, r, obj=None): return False

@admin.register(EmailTemplate)
class EmailTemplateAdmin(admin.ModelAdmin):
    list_display = ("status", "subject", "active")
    list_editable = ("active",)

from django.core import signing
from .backup import create_backup
from django.core.mail import send_mail

@admin.action(description="Send to all active subscribers", permissions=["change"])
def send_campaign(modeladmin, request, queryset):
    subscribers = list(Subscriber.objects.filter(active=True))
    for campaign in queryset:
        if campaign.sent_at:
            modeladmin.message_user(request, f"'{campaign}' was already sent.", "warning")
            continue
        sent = 0
        for sub in subscribers:
            link = request.build_absolute_uri(reverse("unsubscribe", args=[signing.dumps(sub.email, salt="unsub")]))
            sent += send_mail(campaign.subject, f"{campaign.body}\n\n---\nUnsubscribe / সাবস্ক্রিপশন বন্ধ: {link}", None, [sub.email], fail_silently=True)
        campaign.sent_at, campaign.sent_count = timezone.now(), sent
        campaign.save()
        modeladmin.message_user(request, f"'{campaign}': {sent} email(s) sent.")

@admin.register(Campaign)
class CampaignAdmin(admin.ModelAdmin):
    list_display = ("subject", "sent_at", "sent_count")
    actions = [send_campaign]
    def get_readonly_fields(self, r, obj=None): return ("subject", "body") if obj and obj.sent_at else ()

@admin.action(description="Block the phone number of selected orders", permissions=["change"])
def block_numbers(modeladmin, request, queryset):
    from .security import norm_phone
    added = 0
    for phone in {norm_phone(o.phone) for o in queryset}:
        if phone and BlockedNumber.objects.get_or_create(phone=phone, defaults={"reason": "Blocked from order list"})[1]:
            added += 1
    modeladmin.message_user(request, f"{added} number(s) blocked.")

order_admin.actions = [*order_admin.actions, status_action("Hold", "Put on hold (verify first)"), block_numbers]
admin.site.register(BlockedNumber)

from .leads import create_order_from_lead

@admin.action(description="Mark as contacted", permissions=["change"])
def mark_contacted(modeladmin, request, queryset):
    queryset.update(status="Contacted")

@admin.action(description="Create order from this", permissions=["change"])
def create_order(modeladmin, request, queryset):
    from .views import site_settings
    for lead in queryset:
        try:
            order = create_order_from_lead(lead, site_settings())
            modeladmin.message_user(request, f"Order #{order.pk} created for {order.phone}.")
        except ValueError as problem:
            modeladmin.message_user(request, f"{lead.phone}: {problem}", "error")

@admin.register(IncompleteOrder)
class IncompleteOrderAdmin(admin.ModelAdmin):
    list_display = ("updated", "phone", "name", "items", "total", "status", "contact")
    list_filter = ("status",)
    search_fields = ("phone", "name")
    actions = [mark_contacted, create_order]
    readonly_fields = ("phone", "name", "district", "area", "address", "cart", "total", "created", "updated")
    def has_add_permission(self, r): return False
    @admin.display(description="Cart")
    def items(self, obj):
        return ", ".join(f"{line['name']}{' (' + line['variant'] + ')' if line.get('variant') else ''} ×{line['qty']}" for line in obj.cart)
    @admin.display(description="Call / WhatsApp")
    def contact(self, obj):
        return format_html('<a href="tel:{0}">Call</a> | <a href="https://wa.me/88{0}" target="_blank" rel="noopener">WhatsApp</a>', obj.phone)

from django.db import transaction
from django.db.models import F

@admin.action(description="Move to trash (can be restored for 30 days)", permissions=["change"])
def move_to_trash(modeladmin, request, queryset):
    for order in queryset:
        restock = order.status in ("Pending", "Hold") and not order.restocked
        with transaction.atomic():
            if restock:
                for item in order.items.all():
                    Product.objects.filter(pk=item.product_id).update(stock=F("stock") + item.quantity)
                    if item.variant_id:
                        Variant.objects.filter(pk=item.variant_id).update(stock=F("stock") + item.quantity)
            Order.all_objects.filter(pk=order.pk).update(deleted_at=timezone.now(), trash_restocked=restock)

@admin.action(description="Restore selected orders", permissions=["change"])
def restore_orders(modeladmin, request, queryset):
    for order in queryset:
        try:
            with transaction.atomic():
                if order.trash_restocked:
                    for item in order.items.all():
                        if not Product.objects.filter(pk=item.product_id, stock__gte=item.quantity).update(stock=F("stock") - item.quantity):
                            raise ValueError(item.product.name)
                        if item.variant_id and not Variant.objects.filter(pk=item.variant_id, stock__gte=item.quantity).update(stock=F("stock") - item.quantity):
                            raise ValueError(item.product.name)
                Order.all_objects.filter(pk=order.pk).update(deleted_at=None, trash_restocked=False)
        except ValueError as problem:
            modeladmin.message_user(request, f"Order #{order.pk} not restored: not enough stock for {problem}.", "error")

order_admin.actions = [*order_admin.actions, move_to_trash]

@admin.register(TrashedOrder)
class TrashedOrderAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "phone", "total", "status", "deleted_at")
    actions = [restore_orders]
    def has_add_permission(self, r): return False
    def has_change_permission(self, r, obj=None): return False
    def has_delete_permission(self, r, obj=None): return r.user.is_superuser

admin.site.register(SearchWord)

@admin.register(SearchMiss)
class SearchMissAdmin(admin.ModelAdmin):
    list_display = ("query", "count", "last_seen")
    search_fields = ("query",)
    def has_add_permission(self, r): return False
    def has_change_permission(self, r, obj=None): return False

@admin.register(LandingPage)
class LandingPageAdmin(admin.ModelAdmin):
    list_display = ("slug", "product", "active", "open")
    list_editable = ("active",)
    @admin.display(description="Page")
    def open(self, obj):
        return format_html('<a href="/lp/{}/" target="_blank">Open</a>', obj.slug)

@admin.register(AdsPage)
class AdsPageAdmin(admin.ModelAdmin):
    list_display = ("slug", "title", "active", "open")
    list_editable = ("active",)
    filter_horizontal = ("categories", "products")
    @admin.display(description="Page")
    def open(self, obj):
        return format_html('<a href="/ads/{}/" target="_blank">Open</a>', obj.slug)

admin.site.register(Redirect)

@admin.register(Backup)
class BackupAdmin(admin.ModelAdmin):
    list_display = ("created", "note", "kilobytes", "download")
    fields = ("note",)
    def has_module_permission(self, r): return r.user.is_superuser
    def has_view_permission(self, r, obj=None): return r.user.is_superuser
    def has_add_permission(self, r): return r.user.is_superuser
    def has_change_permission(self, r, obj=None): return False
    def has_delete_permission(self, r, obj=None): return r.user.is_superuser
    def save_model(self, request, obj, form, change):
        backup = create_backup(obj.note or "manual")
        obj.pk, obj.id, obj._state.adding = backup.pk, backup.pk, False
    @admin.display(description="Size (KB)")
    def kilobytes(self, obj): return obj.size // 1024
    @admin.display(description="File")
    def download(self, obj): return format_html('<a href="/backup/{}/download/">Download</a>', obj.pk)
