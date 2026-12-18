from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth.views import LoginView, LogoutView, PasswordChangeDoneView, PasswordChangeView, PasswordResetCompleteView, PasswordResetConfirmView, PasswordResetDoneView, PasswordResetView
from django.urls import path
from shop import views as v
urlpatterns = [
    path(settings.ADMIN_URL, admin.site.urls),
    path("", v.home, name="home"),
    path("product/<int:pk>/", v.product, name="product"),
    path("cart/", v.cart, name="cart"),
    path("checkout/", v.checkout, name="checkout"),
    path("track/", v.track, name="track"),
    path("register/", v.register, name="register"),
    path("login/", LoginView.as_view(template_name="auth.html", extra_context={"title": "লগইন", "title_en": "Login"}), name="login"),
    path("logout/", LogoutView.as_view(next_page="home"), name="logout"),
    path("account/", v.account, name="account"),
    path("wish/<int:pk>/", v.wish, name="wish"),
    path("report/", v.report, name="report"),
    path("page/<slug:slug>/", v.page, name="page"),
    path("return/<int:pk>/", v.return_order, name="return"),
    path("lang/<str:code>/", v.set_language),
    path("robots.txt", v.robots),
    path("sitemap.xml", v.sitemap),
    path("password-reset/", PasswordResetView.as_view(template_name="auth.html", extra_context={"title": "পাসওয়ার্ড রিসেট", "title_en": "Reset password"}), name="password_reset"),
    path("password-reset/sent/", PasswordResetDoneView.as_view(template_name="reset_info.html", extra_context={"text": "অ্যাকাউন্ট থাকলে রিসেট লিংক ইমেইলে পাঠানো হয়েছে।", "text_en": "If an account exists, a reset link was emailed."}), name="password_reset_done"),
    path("reset/<uidb64>/<token>/", PasswordResetConfirmView.as_view(template_name="auth.html", extra_context={"title": "নতুন পাসওয়ার্ড", "title_en": "New password"}), name="password_reset_confirm"),
    path("reset/done/", PasswordResetCompleteView.as_view(template_name="reset_info.html", extra_context={"text": "পাসওয়ার্ড বদলানো হয়েছে। এখন লগইন করুন।", "text_en": "Your password was changed. Please log in."}), name="password_reset_complete"),
    path("profile/", v.profile, name="profile"),
    path("invoice/<int:pk>/", v.invoice, name="invoice"),
    path("password-change/", PasswordChangeView.as_view(template_name="auth.html", extra_context={"title": "পাসওয়ার্ড বদলান", "title_en": "Change password"}), name="password_change"),
    path("password-change/done/", PasswordChangeDoneView.as_view(template_name="reset_info.html", extra_context={"text": "পাসওয়ার্ড বদলানো হয়েছে।", "text_en": "Your password was changed."}), name="password_change_done"),
    path("subscribe/", v.subscribe, name="subscribe"),
    path("contact/", v.contact, name="contact"),
    path("quote/", v.quote, name="quote"),
    path("quick/<int:pk>/", v.quick, name="quick"),
    path("compare/", v.compare, name="compare"),
    path("manifest.webmanifest", v.manifest),
    path("sw.js", v.service_worker),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
