import os
from django.core.wsgi import get_wsgi_application
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
application = get_wsgi_application()

if os.environ.get("AUTO_BACKUP") == "1":
    import threading
    import time

    def _auto_backup():
        while True:
            time.sleep(3600)
            try:
                from django.utils import timezone
                from shop.backup import create_backup
                from shop.models import Backup
                now = timezone.localtime()
                if now.hour >= 3 and not Backup.objects.filter(created__date=now.date()).exists():
                    create_backup("auto")
            except Exception:
                pass

    threading.Thread(target=_auto_backup, daemon=True).start()
