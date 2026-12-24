from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from shop.models import Location, PaymentMethod, Product, SiteSettings

class Command(BaseCommand):
    help = "Shows what is ready and what still needs setup"

    def handle(self, *args, **options):
        s = SiteSettings.objects.first()
        engine = settings.DATABASES["default"]["ENGINE"].rsplit(".", 1)[-1]
        checks = [
            (not settings.DEBUG, "DEBUG বন্ধ আছে", "DEBUG=0 দিন"),
            (len(settings.SECRET_KEY) >= 40, "SECRET_KEY শক্ত", "৫০ অক্ষরের SECRET_KEY দিন"),
            (engine == "postgresql", "PostgreSQL ডাটাবেজ", f"এখন {engine} চলছে, DATABASE_URL দিন"),
            (settings.STORAGES["default"]["BACKEND"].endswith("CloudinaryStorage"), "Cloudinary ছবি-স্টোরেজ", "CLOUDINARY_URL দিন"),
            (settings.EMAIL_BACKEND.endswith("smtp.EmailBackend"), "ইমেইল পাঠানো (SMTP)", "EMAIL_HOST, EMAIL_USER, EMAIL_PASSWORD দিন"),
            (get_user_model().objects.filter(is_superuser=True).exists(), "অ্যাডমিন অ্যাকাউন্ট আছে", "DJANGO_SUPERUSER_* দিন বা createsuperuser চালান"),
            (s is not None, "Site settings সেভ করা হয়েছে", "অ্যাডমিনে Site settings যোগ করুন"),
            (bool(s and s.logo), "লোগো আছে (অ্যাপ আইকনও এটি)", "৫১২×৫১২ PNG লোগো দিন"),
            (PaymentMethod.objects.filter(active=True).exists(), "পেমেন্ট মেথড (বিকাশ/নগদ) আছে", "অ্যাডমিনে Payment methods যোগ করুন"),
            (Product.objects.filter(published=True).exists(), "প্রকাশিত পণ্য আছে", "অ্যাডমিনে পণ্য যোগ করুন"),
            (Location.objects.count() > 100, "এলাকার তালিকা আছে", "seed_locations চালান"),
        ]
        for ok, good, todo in checks:
            self.stdout.write(f"{'✅' if ok else '⚠️ '} {good}" if ok else f"⚠️  করতে হবে: {todo}")
