# লাইভ করার ধাপ
1. নিজের কম্পিউটারে: `python manage.py makemigrations shop`, তারপর `python manage.py test shop`
2. `shop/migrations/` ফোল্ডারসহ কোড GitHub-এ দিন (`.env` দেবেন না)।
3. Python ও PostgreSQL সাপোর্ট করে এমন হোস্টিং নিন।
4. Environment variable: DEBUG=0, লম্বা র‍্যান্ডম SECRET_KEY, ALLOWED_HOSTS=আপনার-ডোমেইন, ADMIN_URL=নিজের-গোপন-পথ/, POSTGRES_*
5. Build: `pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate`
6. Start: `gunicorn config.wsgi`
7. একবার: `python manage.py createsuperuser` ও `python manage.py setup_roles`
8. ডোমেইন ও HTTPS চালু করুন, ডেটাবেসের নিয়মিত ব্যাকআপ রাখুন।

**ছবি:** লাইভে `CLOUDINARY_URL` সেট করুন (Cloudinary ড্যাশবোর্ডে পাবেন), নইলে আপলোড করা ছবি দেখাবে না।

**পাসওয়ার্ড রিসেট:** `EMAIL_*` ভ্যারিয়েবল সেট না করলে মেইল যাবে না।
