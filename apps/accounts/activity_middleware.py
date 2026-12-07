from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone


ACTIVITY_UPDATE_SECONDS = 60


class PlayerActivityMiddleware:

    EXCLUDED_PATHS = (
        "/admin/",
        "/static/",
        "/media/",
        "/banned/",
        "/chat/support/",
        "/logout/",
        "/accounts/logout/",
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):

        response = self.get_response(request)

        user = request.user

        if not user.is_authenticated:
            return response

        if not user.is_active:
            return response

        if request.path.startswith(self.EXCLUDED_PATHS):
            return response

        if not 200 <= response.status_code < 400:
            return response

        now = timezone.now()

        cutoff = now - timedelta(
            seconds=ACTIVITY_UPDATE_SECONDS,
        )

        last_activity = user.last_activity_at

        if last_activity is not None and last_activity > cutoff:
            return response

        get_user_model().objects.filter(
            pk=user.pk,
            is_active=True,
        ).filter(
            Q(last_activity_at__isnull=True)
            | Q(last_activity_at__lte=cutoff)
        ).update(
            last_activity_at=now,
        )

        return response
