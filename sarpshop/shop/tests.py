from datetime import timedelta
from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from django.core.exceptions import ValidationError
from .models import SiteSettings, Category, HomeSection, Coupon, Order, Product, StaffAccess, Subscriber

class ShopTests(TestCase):
    def setUp(self):
        cache.clear()
        cat = Category.objects.create(name="Test")
        self.p = Product.objects.create(category=cat, name="Pen", sku="P1", price=100, stock=5)

    def buy(self, qty=2, **extra):
        self.client.post("/cart/", {"id": self.p.pk, "qty": qty})
        self.client.get("/checkout/")
        data = {"name": "A", "phone": "01712345678", "district": "Kushtia", "area": "Sadar", "address": "Road 1", "payment": "COD", "token": self.client.session["token"], **extra}
        return self.client.post("/checkout/", data), data

    def stock(self):
        self.p.refresh_from_db()
        return self.p.stock

    def test_order_total_stock_duplicate_and_cancel(self):
        _, data = self.buy()
        self.client.post("/checkout/", data)
        self.assertEqual(Order.objects.count(), 1)
        order = Order.objects.get()
        self.assertEqual((order.total, self.stock()), (300, 3))
        order.status = "Cancelled"
        order.save()
        self.assertEqual(self.stock(), 5)

    def test_expired_coupon_creates_nothing(self):
        Coupon.objects.create(code="OLD", percent=10, expires=timezone.localdate() - timedelta(days=1))
        self.buy(coupon="OLD")
        self.assertEqual((Order.objects.count(), self.stock()), (0, 5))

    def test_tracking_needs_matching_phone(self):
        self.buy()
        r = self.client.post("/track/", {"id": Order.objects.get().pk, "phone": "01800000000"})
        self.assertIsNone(r.context["order"])

    def test_report_is_protected(self):
        self.client.force_login(User.objects.create_user("u", password="pass-12345"))
        self.assertEqual(self.client.get("/report/").status_code, 403)

    def test_expired_staff_and_login_lock(self):
        user = User.objects.create_user("g", password="pass-12345")
        access = StaffAccess.objects.create(user=user, expires=timezone.now() - timedelta(minutes=1))
        self.assertFalse(self.client.login(username="g", password="pass-12345"))
        access.delete()
        cache.clear()
        for _ in range(5):
            self.client.post("/login/", {"username": "g", "password": "wrong"})
        self.client.post("/login/", {"username": "g", "password": "pass-12345"})
        self.assertNotIn("_auth_user_id", self.client.session)

class PasswordResetTests(TestCase):
    def test_reset_mail_is_sent(self):
        User.objects.create_user("r", email="r@example.com", password="pass-12345")
        self.client.post("/password-reset/", {"email": "r@example.com"})
        self.assertEqual(len(mail.outbox), 1)

class InvoiceTests(TestCase):
    def test_customer_cannot_open_invoice(self):
        order = Order.objects.create(name="A", phone="01712345678", district="x", area="y", address="z")
        self.client.force_login(User.objects.create_user("c", password="pass-12345"))
        self.assertEqual(self.client.get(f"/invoice/{order.pk}/").status_code, 403)

class SubscribeTests(TestCase):
    def test_duplicate_email_saved_once(self):
        for _ in range(2):
            self.client.post("/subscribe/", {"email": "a@example.com"})
        self.assertEqual(Subscriber.objects.count(), 1)

class FlashSaleTests(TestCase):
    def test_expired_sale_uses_normal_price(self):
        p = Product(price=100, sale_price=80, sale_ends=timezone.now() - timedelta(minutes=1))
        self.assertEqual(p.current_price, 100)
        p.sale_ends = timezone.now() + timedelta(hours=1)
        self.assertEqual(p.current_price, 80)

class PrivacyTests(TestCase):
    def test_user_sees_only_own_orders(self):
        a = User.objects.create_user("a", password="pass-12345")
        b = User.objects.create_user("b", password="pass-12345")
        Order.objects.create(user=b, name="B", phone="01712345678", district="x", area="y", address="z")
        self.client.force_login(a)
        self.assertEqual(len(self.client.get("/account/").context["orders"]), 0)

class BuyNowTests(TestCase):
    def test_order_now_goes_to_checkout(self):
        cat = Category.objects.create(name="C")
        p = Product.objects.create(category=cat, name="Pen", sku="B1", price=100, stock=5)
        r = self.client.post("/cart/", {"id": p.pk, "add": "1", "buy": "1"})
        self.assertRedirects(r, "/checkout/")
        self.assertContains(self.client.get("/quote/?district=Kushtia"), '"total": 200')

class SmokeTests(TestCase):
    """Every public and staff page must load."""
    def test_pages_load(self):
        cat = Category.objects.create(name="C")
        p = Product.objects.create(category=cat, name="Pen", sku="S1", price=100, stock=5)
        User.objects.create_superuser("boss", "b@example.com", "pass-12345")
        public = ["/", f"/product/{p.pk}/", "/cart/", "/track/", "/login/", "/register/", "/contact/", "/password-reset/", "/sitemap.xml", "/robots.txt", "/?offers=1"]
        for url in public:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)
        self.client.login(username="boss", password="pass-12345")
        self.client.post("/cart/", {"id": p.pk, "qty": 1})
        for url in ["/checkout/", "/account/", "/profile/", "/password-change/", "/report/", "/manage-panel/"]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)
        for model in ["shop/product", "shop/order", "shop/category", "shop/banner", "shop/paymentmethod", "shop/location", "shop/sitesettings", "auth/user"]:
            for url in (f"/manage-panel/{model}/", f"/manage-panel/{model}/add/"):
                if url == "/manage-panel/shop/order/add/":
                    continue
                with self.subTest(url=url):
                    self.assertEqual(self.client.get(url).status_code, 200)

class AdminMenuTests(TestCase):
    def test_control_panel_menu(self):
        self.client.force_login(User.objects.create_superuser("m", "m@example.com", "pass-12345"))
        for url in ["/manage-panel/", "/manage-panel/shop/product/"]:
            self.assertContains(self.client.get(url), "/manage-panel/shop/banner/")

class DashboardTests(TestCase):
    def test_dashboard_with_orders(self):
        Order.objects.create(name="A", phone="01712345678", district="x", area="y", address="z", total=100)
        self.client.force_login(User.objects.create_superuser("d", "d@example.com", "pass-12345"))
        self.assertContains(self.client.get("/report/"), "conic-gradient")

class QuickCompareTests(TestCase):
    def test_quick_view_and_compare(self):
        cat = Category.objects.create(name="C")
        a = Product.objects.create(category=cat, name="Alpha", sku="Q1", price=10, stock=1)
        b = Product.objects.create(category=cat, name="Beta", sku="Q2", price=20, stock=1, published=False)
        self.assertContains(self.client.get(f"/quick/{a.pk}/"), "Alpha")
        self.assertEqual(self.client.get(f"/quick/{b.pk}/").status_code, 404)
        self.client.post("/compare/", {"id": a.pk})
        self.client.post("/compare/", {"id": b.pk})
        self.assertContains(self.client.get("/compare/"), "Alpha")
        self.assertNotContains(self.client.get("/compare/"), "Beta")
        self.client.post("/compare/", {"id": a.pk})
        self.assertNotContains(self.client.get("/compare/"), "Alpha")

class AnalyticsAppTests(TestCase):
    def test_ids_are_validated(self):
        s = SiteSettings(ga_id="bad id", pixel_id="12")
        with self.assertRaises(ValidationError):
            s.full_clean()

    def test_manifest_service_worker_and_consent_banner(self):
        SiteSettings.objects.create(ga_id="G-ABCD1234")
        self.assertEqual(self.client.get("/manifest.webmanifest").json()["start_url"], "/")
        self.assertEqual(self.client.get("/sw.js")["Content-Type"], "application/javascript")
        self.assertContains(self.client.get("/"), 'data-ga="G-ABCD1234"')

class HomeBuilderTests(TestCase):
    def test_only_active_sections_show_in_order(self):
        HomeSection.objects.create(key="new", title="NEWTITLE", order=1)
        HomeSection.objects.create(key="flash", title="OFFTITLE", order=0, active=False)
        Product.objects.create(category=Category.objects.create(name="C"), name="Pen", sku="H1", price=10, stock=1)
        html = self.client.get("/").content.decode()
        self.assertIn("NEWTITLE", html)
        self.assertNotIn("OFFTITLE", html)

class EnglishTests(TestCase):
    def test_english_pages_and_messages(self):
        self.client.get("/lang/en/")
        self.assertContains(self.client.get("/track/"), "Order ID")
        r = self.client.post("/track/", {"id": "1", "phone": "01700000000"})
        self.assertContains(r, "Order not found")
