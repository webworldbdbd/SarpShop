from django.conf import settings
from django.http import HttpResponse, HttpResponsePermanentRedirect
from .models import SiteSettings

class Maintenance:
    def __init__(self, get_response): self.get_response = get_response
    def __call__(self, request):
        open_paths = ("/" + settings.ADMIN_URL, "/login/", "/static/", "/media/", "/health/")
        if not request.user.is_staff and not request.path.startswith(open_paths):
            s = SiteSettings.objects.first()
            if s and s.maintenance:
                return HttpResponse("<meta charset=utf-8><h1>সাইটের কাজ চলছে। একটু পরে আসুন।</h1>", status=503)
        return self.get_response(request)


class OldLinks:
    """Sends visitors of old addresses to the new page instead of an empty 404."""
    def __init__(self, get_response): self.get_response = get_response
    def __call__(self, request):
        response = self.get_response(request)
        if response.status_code == 404:
            from .models import Redirect
            target = Redirect.objects.filter(old_path=request.path).values_list("new_path", flat=True).first()
            if target:
                return HttpResponsePermanentRedirect(target)
        return response
