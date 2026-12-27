from apps.anti_bot.outcomes import outcome_for_response
import logging

from time import perf_counter

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import RequestObservation


logger = logging.getLogger(__name__)

ACTION_MAP = {
    "battle:battle": "exploration",
    "battle:arena_battle": "arena",
    "game:fishing_start": "fishing_start",
    "game:fishing_finish": "fishing_finish",
    "shop:create_market_listing": "market_list",
    "shop:create_equipment_listing": "market_equipment_list",
    "shop:buy_market_listing": "market_buy",
    "shop:cancel_market_listing": "market_cancel",
}


class AntiBotObservationMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def process_view(
        self, request, view_func, view_args, view_kwargs
    ):
        if not getattr(settings, "BOT_MONITOR_ENABLED", False):
            return None

        if request.method != "POST":
            return None

        match = getattr(request, "resolver_match", None)

        if match is None:
            return None

        action = ACTION_MAP.get(match.view_name)

        if action is None:
            return None

        user = getattr(request, "user", None)

        if user is None or not user.is_authenticated:
            return None

        timing = getattr(request, "_bot_monitor_start", None)

        if timing is not None:
            request._bot_monitor_meta = (
                user.pk,
                action,
                timing,
            )

        return None

    def __call__(self, request):
        if not getattr(settings, "BOT_MONITOR_ENABLED", False):
            return self.get_response(request)

        request._bot_monitor_start = (
            timezone.now(),
            perf_counter(),
        )

        response = self.get_response(request)

        meta = getattr(request, "_bot_monitor_meta", None)

        if meta is None:
            return response

        user_id, action, timing = meta
        received_at, started = timing

        duration_ms = max(
            0,
            min(
                int((perf_counter() - started) * 1000),
                2147483647,
            ),
        )

        try:
            # Keep observation writes outside the game view.
            with transaction.atomic():
                RequestObservation.objects.create(
                    outcome=outcome_for_response(request, response),
                    user_id=user_id,
                    action=action,
                    received_at=received_at,
                    duration_ms=duration_ms,
                    http_status=response.status_code,
                )

        except Exception:
            # Observation failure must not change game responses.
            logger.warning(
                "BOT observation could not be recorded"
            )

        return response
