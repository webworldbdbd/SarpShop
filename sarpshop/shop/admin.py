from django.contrib import admin
from django.utils.html import format_html
from .models import *
admin.site.site_header = "SarpShop Admin"

class Variants(admin.TabularInline):
    model, extra = Variant, 0

@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "sku", "category", "price", "sale_price", "stock", "published")
    list_filter = ("category", "published")
    search_fields = ("name", "sku")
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
    list_display = ("id", "name", "phone", "district", "total", "payment", "trx_id", "paid", "status", "created", "invoice")
    list_filter = ("status", "created")
    def invoice(self, obj): return format_html('<a href="/invoice/{}/">Print</a>', obj.pk)
    search_fields = ("id", "phone", "name")
    readonly_fields = ("delivery", "total", "discount", "payment", "trx_id")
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

@admin.action(description="Download CSV", permissions=["view"])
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
    Variant.objects.filter(product__in=queryset).update(stock=0)
    queryset.update(stock=0)

product_admin = admin.site._registry[Product]
product_admin.inlines = [Images, Videos, Variants]
product_admin.list_editable = ("price", "sale_price", "published")
product_admin.actions = [*product_admin.actions, stock_out]

admin.site.unregister(Category)
@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "parent", "active")
    list_editable = ("active",)

admin.site.unregister(SiteSettings)
@admin.register(SiteSettings)
class SettingsAdmin(admin.ModelAdmin):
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
@admin.register(User)
class AccountAdmin(UserAdmin):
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
