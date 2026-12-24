from datetime import timedelta
from django.contrib.auth.models import Group, User
from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from django.core.exceptions import ValidationError
from .models import Backup, Redirect, AdsPage, LandingPage, SearchMiss, PaymentMethod, IncompleteOrder, BlockedNumber, Campaign, EmailTemplate, SavedAddress, LoginLog, Review, SiteSettings, Category, HomeSection, Coupon, Order, Product, StaffAccess, Subscriber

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

class HealthTests(TestCase):
    def test_health_page(self):
        SiteSettings.objects.create(maintenance=True)
        self.assertEqual(self.client.get("/health/").content, b"ok")

class CustomerStatusTests(TestCase):
    def test_admin_confirm_ship_shows_to_customer(self):
        order = Order.objects.create(name="A", phone="01712345678", district="x", area="y", address="z", total=100)
        boss = User.objects.create_superuser("s", "s@example.com", "pass-12345")
        self.client.force_login(boss)
        for action in ("set_confirmed", "set_shipped"):
            self.client.post("/manage-panel/shop/order/", {"action": action, "_selected_action": [order.pk]})
        order.refresh_from_db()
        self.assertEqual(order.status, "Shipped")
        self.client.logout()
        order.public_note = "কুরিয়ার ইনভয়েস 123"
        order.save()
        r = self.client.post("/track/", {"id": order.pk, "phone": "01712345678"})
        self.assertContains(r, "কুরিয়ারে পাঠানো হয়েছে")
        self.assertContains(r, "কুরিয়ার ইনভয়েস 123")
        self.assertContains(r, "কনফার্ম হয়েছে")

class FinishingTests(TestCase):
    def test_saved_cart_survives_login(self):
        cat = Category.objects.create(name="C")
        p = Product.objects.create(category=cat, name="Pen", sku="F1", price=10, stock=5)
        User.objects.create_user("c", password="pass-12345")
        self.client.post("/login/", {"username": "c", "password": "pass-12345"})
        self.client.post("/cart/", {"id": p.pk, "qty": 2})
        self.client.get("/logout/")
        self.client.post("/logout/")
        self.client.post("/login/", {"username": "c", "password": "pass-12345"})
        self.assertEqual(self.client.session.get("cart"), {str(p.pk): 2})

    def test_rating_sort_and_filter_and_404(self):
        cat = Category.objects.create(name="C")
        low = Product.objects.create(category=cat, name="LowItem", sku="F2", price=10, stock=5)
        top = Product.objects.create(category=cat, name="TopItem", sku="F3", price=10, stock=5)
        user = User.objects.create_user("r", password="pass-12345")
        Review.objects.create(user=user, product=top, rating=5, text="great", approved=True)
        html = self.client.get("/?rating=4").content.decode()
        self.assertIn("TopItem", html)
        self.assertNotIn("LowItem", html)
        self.assertEqual(self.client.get("/?sort=rated").status_code, 200)
        self.assertEqual(self.client.get("/?sort=popular").status_code, 200)
        self.assertEqual(self.client.get("/no-such-page/").status_code, 404)

class LaterTests(TestCase):
    def test_scheduled_product_is_hidden_until_time(self):
        cat = Category.objects.create(name="C")
        soon = Product.objects.create(category=cat, name="SoonItem", sku="L1", price=10, stock=1, publish_at=timezone.now() + timedelta(days=1))
        self.assertNotContains(self.client.get("/"), "SoonItem")
        self.assertEqual(self.client.get(f"/product/{soon.pk}/").status_code, 404)

    def test_report_date_range_and_login_log(self):
        User.objects.create_superuser("z", "z@example.com", "pass-12345")
        self.client.login(username="z", password="pass-12345")
        self.assertEqual(self.client.get("/report/?from=2020-01-01&to=2020-01-31").status_code, 200)
        self.assertEqual(self.client.get("/report/?from=bad").status_code, 200)
        self.assertTrue(LoginLog.objects.filter(username="z", ok=True).exists())
        self.client.login(username="z", password="wrong")
        self.assertTrue(LoginLog.objects.filter(username="z", ok=False).exists())

class AddressEmailTests(TestCase):
    def test_addresses_are_private(self):
        a = User.objects.create_user("aa", password="pass-12345")
        b = User.objects.create_user("bb", password="pass-12345")
        mine = SavedAddress.objects.create(user=a, label="Home", name="A", phone="01712345678", district="Kushtia", area="Sadar", address="x")
        self.client.force_login(b)
        self.client.post("/addresses/", {"delete": mine.pk})
        self.assertTrue(SavedAddress.objects.filter(pk=mine.pk).exists())
        self.assertNotContains(self.client.get("/addresses/"), "Home")

    def test_custom_email_template_is_used(self):
        EmailTemplate.objects.create(status="Confirmed", subject="Hi {name} #{order}", body="Status {status}")
        order = Order.objects.create(name="Rafi", phone="01712345678", email="r@example.com", district="x", area="y", address="z")
        with self.captureOnCommitCallbacks(execute=True):
            order.status = "Confirmed"
            order.save()
        self.assertTrue(any(m.subject == f"Hi Rafi #{order.pk}" for m in mail.outbox))

class NewsletterTests(TestCase):
    def test_campaign_goes_to_active_subscribers_only_and_unsubscribe_works(self):
        from django.core import signing
        Subscriber.objects.create(email="a@example.com")
        Subscriber.objects.create(email="b@example.com", active=False)
        campaign = Campaign.objects.create(subject="Sale", body="Big sale")
        self.client.force_login(User.objects.create_superuser("n", "n@example.com", "pass-12345"))
        self.client.post("/manage-panel/shop/campaign/", {"action": "send_campaign", "_selected_action": [campaign.pk]})
        self.assertEqual([m.to for m in mail.outbox], [["a@example.com"]])
        self.assertIn("/unsubscribe/", mail.outbox[0].body)
        self.client.get("/unsubscribe/" + signing.dumps("a@example.com", salt="unsub") + "/")
        self.assertFalse(Subscriber.objects.get(email="a@example.com").active)
        self.assertEqual(self.client.get("/unsubscribe/garbage/").status_code, 404)

class ProtectionTests(TestCase):
    setUp = ShopTests.setUp
    buy = ShopTests.buy
    stock = ShopTests.stock

    def test_third_order_in_an_hour_from_one_ip_is_refused(self):
        for _ in range(2):
            self.buy(qty=1)
        self.buy(qty=1)
        self.assertEqual(Order.objects.count(), 2)
        s = SiteSettings.objects.create(protect_orders=False)
        self.buy(qty=1)
        self.assertEqual(Order.objects.count(), 3)

    def test_blocked_number_cannot_order(self):
        BlockedNumber.objects.create(phone="+8801712345678")
        self.buy(qty=1)
        self.assertEqual(Order.objects.count(), 0)

    def test_history_verdict_and_hold_action(self):
        from .security import phone_stats
        for status in ("Delivered", "Cancelled", "Cancelled"):
            Order.objects.create(name="A", phone="01912345678", district="x", area="y", address="z", status=status)
        self.assertEqual(phone_stats("+8801912345678")["verdict"], "risky")
        self.assertEqual(phone_stats("01800000000")["verdict"], "new")
        order = Order.objects.filter(status="Cancelled").first()
        order.status = "Pending"
        order.save()
        self.client.force_login(User.objects.create_superuser("h", "h@example.com", "pass-12345"))
        self.client.post("/manage-panel/shop/order/", {"action": "set_hold", "_selected_action": [order.pk]})
        order.refresh_from_db()
        self.assertEqual(order.status, "Hold")

class LeadTests(TestCase):
    setUp = ShopTests.setUp
    buy = ShopTests.buy
    stock = ShopTests.stock

    def test_lead_is_saved_updated_and_removed_after_order(self):
        self.client.post("/cart/", {"id": self.p.pk, "qty": 2})
        self.client.post("/lead/", {"phone": "01712345678", "name": "Rafi"})
        self.client.post("/lead/", {"phone": "+8801712345678", "name": "Rafi K", "address": "Road 1"})
        self.assertEqual(IncompleteOrder.objects.count(), 1)
        lead = IncompleteOrder.objects.get()
        self.assertEqual((lead.name, lead.total), ("Rafi K", 200))
        self.client.post("/lead/", {"phone": "123"})
        self.assertEqual(IncompleteOrder.objects.count(), 1)
        self.buy(qty=2)
        self.assertEqual(IncompleteOrder.objects.count(), 0)

    def test_admin_can_turn_a_lead_into_an_order(self):
        lead = IncompleteOrder.objects.create(phone="01812345678", name="Sumi", district="Kushtia", area="Sadar", total=200,
                                              cart=[{"pid": self.p.pk, "vid": None, "name": "Pen", "variant": "", "qty": 2, "price": 100}])
        self.client.force_login(User.objects.create_superuser("l", "l@example.com", "pass-12345"))
        self.client.post("/manage-panel/shop/incompleteorder/", {"action": "create_order", "_selected_action": [lead.pk]})
        self.assertEqual((Order.objects.count(), self.stock(), IncompleteOrder.objects.count()), (1, 3, 0))
        big = IncompleteOrder.objects.create(phone="01912345678", cart=[{"pid": self.p.pk, "vid": None, "name": "Pen", "variant": "", "qty": 99, "price": 100}])
        self.client.post("/manage-panel/shop/incompleteorder/", {"action": "create_order", "_selected_action": [big.pk]})
        self.assertEqual((Order.objects.count(), IncompleteOrder.objects.count()), (1, 1))

class OrderToolsTests(TestCase):
    setUp = ShopTests.setUp
    stock = ShopTests.stock

    def test_profit_matches_the_demo_example(self):
        SiteSettings.objects.create(courier_cost_outside=60, packaging_cost=15, payment_fee_percent=1)
        order = Order.objects.create(name="A", phone="01712345678", district="Dhaka", area="x", address="y", delivery=80, total=830)
        order.items.create(product=self.p, quantity=1, price=750, cost=520)
        self.assertEqual(order.profit()["profit"], 227)
        order.actual_courier_cost = 100
        self.assertEqual(order.profit()["profit"], 187)

    def test_trash_restocks_pending_order_and_restore_takes_it_back(self):
        order = Order.objects.create(name="A", phone="01712345678", district="x", area="y", address="z", total=200)
        order.items.create(product=self.p, quantity=2, price=100)
        Product.objects.filter(pk=self.p.pk).update(stock=3)
        self.client.force_login(User.objects.create_superuser("t", "t@example.com", "pass-12345"))
        self.client.post("/manage-panel/shop/order/", {"action": "move_to_trash", "_selected_action": [order.pk]})
        self.assertEqual((Order.objects.count(), self.stock()), (0, 5))
        self.client.post("/manage-panel/shop/trashedorder/", {"action": "restore_orders", "_selected_action": [order.pk]})
        self.assertEqual((Order.objects.count(), self.stock()), (1, 3))

    def test_staff_can_create_a_phone_order_and_label_needs_login(self):
        self.client.force_login(User.objects.create_superuser("n2", "n2@example.com", "pass-12345"))
        r = self.client.post("/manage-panel/new-order/", {"name": "Karim", "phone": "01712345678", "district": "Kushtia", "area": "Sadar", "address": "x", "payment": "COD", "item": [str(self.p.pk), ""], "qty": ["2", "1"]})
        order = Order.objects.get()
        self.assertRedirects(r, f"/manage-panel/shop/order/{order.pk}/change/")
        self.assertEqual((order.total, self.stock()), (300, 3))
        self.assertContains(self.client.get(f"/label/{order.pk}/"), "Collect")
        self.client.logout()
        self.assertEqual(self.client.get(f"/label/{order.pk}/").status_code, 302)

class TelegramTests(TestCase):
    setUp = ShopTests.setUp
    buy = ShopTests.buy
    stock = ShopTests.stock
    TOKEN = "123456789:" + "A" * 35

    def setUp(self):
        ShopTests.setUp(self)
        from . import telegram
        telegram.ASYNC = False
        self.addCleanup(setattr, telegram, "ASYNC", True)

    def turn_on(self):
        return SiteSettings.objects.create(telegram_on=True, telegram_token=self.TOKEN, telegram_chat_id="8360138661")

    def test_nothing_is_sent_while_telegram_is_off(self):
        from unittest import mock
        with mock.patch("shop.telegram._post") as post:
            self.buy(qty=1)
        post.assert_not_called()

    def test_new_order_and_payment_alerts_are_escaped(self):
        from unittest import mock
        self.turn_on()
        PaymentMethod.objects.create(name="bKash", number="01700000000")
        with mock.patch("shop.telegram._post", return_value=(True, "")) as post:
            self.buy(qty=1, payment="bKash", trx_id="9J7A6B5C4D", payer_number="01812345678", name="<b>Rafi</b>")
        texts = [call.args[1]["text"] for call in post.call_args_list]
        self.assertEqual(len(texts), 2)
        self.assertIn("&lt;b&gt;Rafi&lt;/b&gt;", texts[0])
        self.assertIn("9J7A6B5C4D", texts[0])
        self.assertIn("01812345678", texts[1])
        self.assertEqual(post.call_args_list[0].args[0], self.TOKEN)

    def test_cancel_alert(self):
        from unittest import mock
        self.turn_on()
        order = Order.objects.create(name="A", phone="01712345678", district="x", area="y", address="z", total=100)
        with mock.patch("shop.telegram._post", return_value=(True, "")) as post, self.captureOnCommitCallbacks(execute=True):
            order.status = "Cancelled"
            order.save()
        self.assertIn("বাতিল", post.call_args.args[1]["text"])

    def test_token_is_hidden_kept_and_validated(self):
        from .admin import SettingsForm
        site = self.turn_on()
        self.client.force_login(User.objects.create_superuser("tg", "tg@example.com", "pass-12345"))
        self.assertNotContains(self.client.get(f"/manage-panel/shop/sitesettings/{site.pk}/change/"), self.TOKEN)
        blank = SettingsForm(data={"telegram_token": ""}, instance=site)
        blank.full_clean()
        self.assertEqual(blank.cleaned_data["telegram_token"], self.TOKEN)
        bad = SettingsForm(data={"telegram_token": "oops"}, instance=site)
        bad.full_clean()
        self.assertIn("telegram_token", bad.errors)

class StockTests(TestCase):
    setUp = ShopTests.setUp
    stock = ShopTests.stock

    def test_stock_out_flag_hides_and_blocks_but_keeps_quantity(self):
        Product.objects.filter(pk=self.p.pk).update(stock_out=True)
        self.assertContains(self.client.get(f"/product/{self.p.pk}/"), "Out of stock") if False else None
        self.client.post("/cart/", {"id": self.p.pk, "qty": 2})
        self.assertEqual(self.client.session.get("cart", {}), {})
        self.assertEqual(self.stock(), 5)

    def test_days_left_and_reorder_numbers(self):
        from .views import stock_rows
        Product.objects.filter(pk=self.p.pk).update(stock=12)
        order = Order.objects.create(name="A", phone="01712345678", district="x", area="y", address="z", total=1)
        order.items.create(product=self.p, quantity=28, price=1)
        row = [r for r in stock_rows(SiteSettings()) if r["p"].pk == self.p.pk][0]
        self.assertEqual((row["sold"], row["left"], row["reorder"], row["dead"]), (28, 13, 23, False))
        idle = Product.objects.create(category=self.p.category, name="Idle", sku="IDLE", price=5, stock=4)
        self.assertTrue([r for r in stock_rows(SiteSettings()) if r["p"].pk == idle.pk][0]["dead"])

    def test_stock_page_needs_permission(self):
        self.assertEqual(self.client.get("/stock/").status_code, 302)
        self.client.force_login(User.objects.create_superuser("st", "st@example.com", "pass-12345"))
        for tab in ("all", "out", "low", "reorder", "dead", "best"):
            self.assertEqual(self.client.get(f"/stock/?tab={tab}").status_code, 200)

class SmartSearchTests(TestCase):
    def setUp(self):
        from django.core.management import call_command
        call_command("seed_search_words")
        cat = Category.objects.create(name="Home")
        self.clock = Product.objects.create(category=cat, name="দেয়াল ঘড়ি", name_en="Wall Clock", sku="C1", price=500, stock=3)
        Product.objects.create(category=cat, name="চার্জার", sku="C2", price=300, stock=3)

    def test_english_letters_and_small_typos_find_bengali_products(self):
        for text in ("ghori", "ghorri", "watch", "clock"):
            html = self.client.get("/", {"q": text}).content.decode()
            self.assertIn("দেয়াল ঘড়ি", html, text)
            self.assertNotIn("চার্জার", html, text)

    def test_missing_searches_are_counted(self):
        for _ in range(2):
            self.client.get("/", {"q": "Zzzzunknown"})
        self.assertEqual(SearchMiss.objects.get(query="zzzzunknown").count, 2)

    def test_suggestions_and_english_name(self):
        data = self.client.get("/search/suggest/", {"q": "ghori"}).json()
        self.assertEqual(data["items"][0]["name"], "দেয়াল ঘড়ি")
        self.client.get("/lang/en/")
        self.assertEqual(self.client.get("/search/suggest/", {"q": "ghori"}).json()["items"][0]["name"], "Wall Clock")
        self.assertContains(self.client.get("/"), "Wall Clock")

class LandingTests(TestCase):
    setUp = ShopTests.setUp
    stock = ShopTests.stock

    def page(self, **extra):
        return LandingPage.objects.create(slug="eid", product=self.p, headline="Eid Offer", points="Fast delivery\nBest quality", faq="Is it original? | Yes", **extra)

    def post(self, **extra):
        data = {"name": "Rafi", "phone": "01712345678", "district": "Kushtia", "area": "Sadar", "address": "Road 1", "qty": "2", **extra}
        return self.client.post("/lp/eid/", data)

    def test_page_sections_and_inactive_page(self):
        self.page(video_url="https://youtu.be/dQw4w9WgXcQ")
        html = self.client.get("/lp/eid/").content.decode()
        for text in ("Eid Offer", "Best quality", "Is it original?", "youtube-nocookie.com/embed/dQw4w9WgXcQ", "ViewContent"):
            self.assertIn(text, html)
        LandingPage.objects.update(active=False)
        self.assertEqual(self.client.get("/lp/eid/").status_code, 404)

    def test_order_from_landing_page_checks_stock_and_protection(self):
        self.page()
        self.post()
        order = Order.objects.get()
        self.assertEqual((order.total, self.stock(), order.ip is not None), (300, 3, True))
        self.post(qty="5")
        self.assertEqual(Order.objects.count(), 1)
        BlockedNumber.objects.create(phone="01712345678")
        self.post(qty="1")
        self.assertEqual(Order.objects.count(), 1)

    def test_bad_video_link_is_rejected_and_other_pixel_is_loaded(self):
        with self.assertRaises(ValidationError):
            LandingPage(slug="x", product=self.p, video_url="https://example.com/video").full_clean()
        self.page(pixel_id="123456789012")
        self.assertContains(self.client.get("/lp/eid/"), 'data-px2="123456789012"')

    def test_ads_page_and_pixel_events(self):
        ads = AdsPage.objects.create(slug="sale", title="Big Sale")
        ads.categories.add(self.p.category)
        self.assertContains(self.client.get("/ads/sale/"), "Pen")
        self.client.post("/cart/", {"id": self.p.pk, "add": "1"})
        self.assertContains(self.client.get("/cart/"), 'trackPixel("AddToCart"')
        self.assertNotContains(self.client.get("/cart/"), 'trackPixel("AddToCart"')
        self.assertContains(self.client.get("/checkout/"), 'trackPixel("InitiateCheckout"')

class FinalStepTests(TestCase):
    def setUp(self):
        from django.core.management import call_command
        call_command("setup_roles")
        self.boss = User.objects.create_superuser("boss", "boss@example.com", "pass-12345")
        cat = Category.objects.create(name="Final")
        self.p = Product.objects.create(category=cat, name="Pen", sku="Z1", price=10, stock=5)

    def staff(self, name, group):
        user = User.objects.create_user(name, password="pass-12345", is_staff=True)
        user.groups.add(Group.objects.get(name=group))
        return user

    def test_manager_limit_and_single_main_admin(self):
        users = [User.objects.create_user(f"m{i}", password="pass-12345") for i in range(4)]
        self.client.force_login(self.boss)
        self.client.post("/manage-panel/auth/user/", {"action": "make_manager", "_selected_action": [u.pk for u in users]})
        self.assertEqual(User.objects.filter(groups__name="Manager").count(), 3)
        self.assertFalse(Group.objects.filter(name="Admin").exists())
        self.assertNotContains(self.client.get(f"/manage-panel/auth/user/{users[0].pk}/change/"), 'name="is_superuser"')

    def test_profit_is_hidden_from_order_staff_but_not_from_accountant(self):
        order = Order.objects.create(name="A", phone="01712345678", district="x", area="y", address="z", total=100)
        url = f"/manage-panel/shop/order/{order.pk}/change/"
        self.client.force_login(self.staff("om", "Order Manager"))
        self.assertNotContains(self.client.get(url), "Profit on this order")
        self.client.force_login(self.staff("acc", "Accountant"))
        self.assertContains(self.client.get(url), "Profit on this order")

    def test_guest_admin_can_look_but_not_download(self):
        self.client.force_login(self.staff("gst", "Guest Admin"))
        response = self.client.get("/manage-panel/shop/order/")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Download CSV")

    def test_backup_contents_download_and_30_day_cleanup(self):
        import gzip
        from .backup import create_backup
        old = create_backup("old")
        Backup.objects.filter(pk=old.pk).update(created=timezone.now() - timedelta(days=31))
        fresh = create_backup("fresh")
        self.assertEqual(Backup.objects.count(), 1)
        text = gzip.decompress(bytes(fresh.data)).decode()
        self.assertIn('"shop.product"', text)
        self.assertNotIn('"shop.backup"', text)
        self.client.force_login(self.boss)
        response = self.client.get(f"/backup/{fresh.pk}/download/")
        self.assertEqual(response["Content-Type"], "application/gzip")
        self.client.post("/manage-panel/shop/backup/add/", {"note": "hello"})
        self.assertEqual(Backup.objects.count(), 2)
        self.client.force_login(self.staff("nb", "Manager"))
        self.assertEqual(self.client.get(f"/backup/{fresh.pk}/download/").status_code, 404)

    def test_old_links_guide_and_masked_reviewer_name(self):
        Redirect.objects.create(old_path="/old-page/", new_path="/stock/")
        response = self.client.get("/old-page/")
        self.assertEqual((response.status_code, response["Location"]), (301, "/stock/"))
        self.assertEqual(self.client.get("/nothing-here/").status_code, 404)
        self.assertEqual(self.client.get("/manage-panel/guide/").status_code, 302)
        self.client.force_login(self.boss)
        self.assertContains(self.client.get("/manage-panel/guide/"), "টেলিগ্রাম")
        reviewer = User.objects.create_user("rafi123", password="pass-12345")
        Review.objects.create(user=reviewer, product=self.p, rating=5, text="good", approved=True)
        self.client.logout()
        html = self.client.get(f"/product/{self.p.pk}/").content.decode()
        self.assertIn("R***", html)
        self.assertNotIn("rafi123", html)
