import html
import json
import os
import threading
import urllib.error
import urllib.request

from django.conf import settings

ASYNC = True  # tests switch this off


def _post(token, payload):
    """Returns (ok, reason). The token is never part of the reason."""
    request = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=6):
            return True, ""
    except urllib.error.HTTPError as error:
        try:
            detail = json.loads(error.read().decode()).get("description", "")
        except Exception:
            detail = ""
        return False, f"HTTP {error.code} {detail}".strip()
    except Exception as error:
        return False, error.__class__.__name__


def credentials(site=None):
    from .models import SiteSettings
    site = site or SiteSettings.objects.first()
    token = (site.telegram_token if site else "") or os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat = (site.telegram_chat_id if site else "") or os.environ.get("TELEGRAM_CHAT_ID", "")
    return (token, chat) if token and chat else None


def config(event=None):
    from .models import SiteSettings
    site = SiteSettings.objects.first()
    if not site or not site.telegram_on or (event and not getattr(site, event)):
        return None
    return credentials(site)


def send(text, event=None):
    conf = config(event)
    if not conf:
        return
    payload = {"chat_id": conf[1], "text": text[:3900], "parse_mode": "HTML", "disable_web_page_preview": True}
    def run():
        try:
            _post(conf[0], payload)
        except Exception:
            pass
    if ASYNC:
        threading.Thread(target=run, daemon=True).start()
    else:
        run()


def site_url():
    url = os.environ.get("SITE_URL", "").rstrip("/")
    if url:
        return url
    hosts = [h for h in settings.ALLOWED_HOSTS if h not in ("127.0.0.1", "localhost", "*") and not h.startswith(".")]
    return f"https://{hosts[0]}" if hosts else ""


def _link(order):
    base = site_url()
    return f"\n🔗 {base}/{settings.ADMIN_URL}shop/order/{order.pk}/change/" if base else ""


def order_placed(order):
    e = html.escape
    items = "\n".join(f"• {e(i.product.name)}{' (' + e(i.variant.name) + ')' if i.variant else ''} × {i.quantity} = ৳{i.price * i.quantity}"
                      for i in order.items.select_related("product", "variant"))
    place = ", ".join(x for x in (order.address, order.union, order.area, order.district, order.division) if x)
    pay = e(order.payment)
    if order.payment != "COD":
        pay += f" | পাঠানো নম্বর: {e(order.payer_number)} | TrxID: <code>{e(order.trx_id)}</code>"
    text = (f"🛒 <b>নতুন অর্ডার #{order.pk}</b>\n👤 {e(order.name)}\n📞 {e(order.phone)}\n✉️ {e(order.email) or '-'}\n📍 {e(place)}\n"
            + (f"📝 {e(order.note)}\n" if order.note else "")
            + f"\n{items}\n\n🚚 ডেলিভারি ৳{order.delivery}" + (f" · 🏷 ছাড় ৳{order.discount}" if order.discount else "")
            + f"\n💰 <b>মোট ৳{order.total}</b>\n💳 {pay}" + _link(order))
    send(text, "tg_new_order")
    if order.payment != "COD":
        send(f"💳 <b>পেমেন্ট জমা, যাচাই করুন</b>\nঅর্ডার #{order.pk} · {pay} · ৳{order.total}" + _link(order), "tg_manual_payment")


def order_cancelled(order):
    send(f"❌ <b>অর্ডার #{order.pk} বাতিল</b>\n{html.escape(order.name)} · {html.escape(order.phone)} · ৳{order.total}" + _link(order), "tg_cancelled")
