# লাইভ করার ধাপ

1. PostgreSQL ডাটাবেজ নিন এবং তার connection string (DATABASE_URL) কপি করুন।
2. ZIP-এর `sarpshop` ফোল্ডারের ফাইলগুলো GitHub-এর private repository-তে আপলোড করুন (ফোল্ডারের গঠন ঠিক রেখে)।
3. হোস্টিংয়ে (Python বা Docker চলে) repository যুক্ত করুন।
   - Build command: `pip install -r requirements.txt`
   - Start command: `sh start.sh`
   - Docker হোস্টিং হলে এই দুটি লাগবে না।
4. Environment variable বসান:

| নাম | মান |
|---|---|
| DEBUG | 0 |
| SECRET_KEY | ৫০ অক্ষরের এলোমেলো লেখা |
| ALLOWED_HOSTS | yourdomain.com,www.yourdomain.com,হোস্টিং-এর-ঠিকানা |
| DATABASE_URL | ১ নম্বরের string |
| CLOUDINARY_URL | cloudinary://924152329839718:YOUR_API_SECRET@qdfqfwlf |
| SITE_URL | https://আপনার-ডোমেইন (টেলিগ্রামের অর্ডার লিঙ্কের জন্য) |
| AUTO_BACKUP | 1 (প্রতিদিন রাত ৩টার পর নিজে ব্যাকআপ নেবে) |
| TRUST_PROXY | 1 (হোস্টিং প্রক্সির পেছনে থাকলে, নইলে ফাঁকা রাখুন) |
| DJANGO_SUPERUSER_USERNAME | আপনার পছন্দের নাম |
| DJANGO_SUPERUSER_EMAIL | webworldbd.Imt@gmail.com |
| DJANGO_SUPERUSER_PASSWORD | শক্ত পাসওয়ার্ড |

5. Deploy দিন। প্রথমবার লগইন হলে DJANGO_SUPERUSER_PASSWORD মুছে দিন।
6. হোস্টিংয়ে ডোমেইন যোগ করে তাদের দেওয়া DNS রেকর্ড বসান।
7. `yourdomain.com/manage-panel/`-এ লগইন করে Site settings, Category, Product, Payment method যোগ করুন।

## ঠিকঠাক চলছে কিনা দেখুন
ডিপ্লয় লগে `site_check` কমান্ডের ফলাফল দেখুন: ✅ মানে ঠিক আছে, ⚠️ মানে কী করতে হবে তা লেখা আছে। হোস্টিংয়ের health check-এ `/health/` দিতে পারেন।

## মনে রাখবেন
- মেইল পাঠাতে EMAIL_HOST, EMAIL_USER, EMAIL_PASSWORD লাগবে।
- কোডের `models.py` পরে বদলালে আগে `makemigrations` করে `shop/migrations` ফোল্ডার repository-তে রাখতে হবে।
