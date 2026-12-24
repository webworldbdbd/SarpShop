import gzip
import io
from datetime import timedelta

from django.core.management import call_command
from django.utils import timezone

from .models import Backup


def create_backup(note=""):
    """Saves all business data as a compressed file and keeps the last 30 days."""
    out = io.StringIO()
    call_command("dumpdata", exclude=["contenttypes", "auth.permission", "sessions", "admin.logentry", "shop.backup", "shop.loginlog"],
                 natural_foreign=True, natural_primary=True, stdout=out)
    data = gzip.compress(out.getvalue().encode("utf-8"))
    backup = Backup.objects.create(note=note, data=data, size=len(data))
    Backup.objects.filter(created__lt=timezone.now() - timedelta(days=30)).delete()
    return backup
