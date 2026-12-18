# SarpShop (ধাপ ১)

## চালানোর নিয়ম (Python 3.10+)
Windows-এ `run.bat` ডাবল ক্লিক করুন, অথবা নিচের কমান্ড দিন।
    python -m venv venv
    venv\Scripts\activate          # Mac/Linux: source venv/bin/activate
    pip install -r requirements.txt
    python manage.py makemigrations shop
    python manage.py migrate
    python manage.py createsuperuser
    python manage.py setup_roles
    python manage.py runserver

দোকান: http://127.0.0.1:8000/   অ্যাডমিন: http://127.0.0.1:8000/manage-panel/

অ্যাডমিনে আগে Site settings (একটি), Category, তারপর Product যোগ করুন।
স্টাফ: Users থেকে "Staff status" দিন, Groups দিয়ে পারমিশন দিন।

`.env.example` শুধু তালিকা; ভ্যারিয়েবলগুলো সিস্টেম বা হোস্টিং-এ সেট করতে হবে।
লাইভ করার আগে: DEBUG=0, শক্ত SECRET_KEY, ALLOWED_HOSTS, static/media হোস্টিং।

রিপোর্ট: /report/

## বাকি আছে
অটোমেটিক পেমেন্ট গেটওয়ে ও কার্ড, রিফান্ড প্রসেস, কুরিয়ার, ডেলিভারি জোন, পাসওয়ার্ড রিসেট, রিভিউ, ভ্যারিয়েন্ট, নোটিফিকেশন, হোমপেজ বিল্ডার, SEO, লগইন রেট লিমিট, অডিট লগ, কাস্টম অ্যাডমিন ডিজাইন, ইংরেজি ভাষা, Cloudinary, পলিসি পেজ, টেস্ট।

পণ্য ইমপোর্ট: `python manage.py import_products products.csv` (কলাম: sku,name,category,price,stock)

`python manage.py seed_locations` দিলে ৮ বিভাগ, ৬৪ জেলা ও কুষ্টিয়ার উপজেলা যোগ হবে। বাকি উপজেলা ও ইউনিয়ন: `python manage.py import_locations locations.csv`
