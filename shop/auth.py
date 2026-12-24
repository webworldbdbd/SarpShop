from django.contrib.auth.backends import ModelBackend
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.utils import timezone

class LimitedBackend(ModelBackend):
    """5 wrong passwords block that username + IP for 15 minutes."""
    def authenticate(self, request, username=None, password=None, **kwargs):
        key = f"login:{request.META.get('REMOTE_ADDR') if request else ''}:{str(username).lower()}".replace(" ", "_")[:200]
        if cache.get(key, 0) >= 5:
            raise PermissionDenied
        user = super().authenticate(request, username=username, password=password, **kwargs)
        if user:
            cache.delete(key)
        else:
            cache.add(key, 0, 900)
            cache.incr(key)
        return user

    def user_can_authenticate(self, user):
        access = getattr(user, "access", None)
        if access and access.expires <= timezone.now():
            return False
        return super().user_can_authenticate(user)
