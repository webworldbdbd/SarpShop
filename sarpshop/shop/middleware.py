from django.conf import settings
from django.http import HttpResponse
from .models import SiteSettings

class Maintenance:
    def __init__(self, get_response): self.get_response = get_response
    def __call__(self, request):
        open_paths = ("/" + settings.ADMIN_URL, "/login/", "/static/", "/media/")
        if not request.user.is_staff and not request.path.startswith(open_paths):
            s = SiteSettings.objects.first()
            if s and s.maintenance:
                return HttpResponse("<meta charset=utf-8><h1>সাইটের কাজ চলছে। একটু পরে আসুন।</h1>", status=503)
        return self.get_response(request)
