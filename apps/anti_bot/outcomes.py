from datetime import timedelta

from django.db.models import Count
from django.utils import timezone


VALID_OUTCOMES = frozenset({
    "unknown",
    "accepted",
    "rejected",
    "cooldown_rejected",
    "arena_claimed",
    "already_finished",
    "too_early",
    "expired",
    "fishing_failed",
    "fishing_success",
    "server_error",
})


def mark_outcome(request, outcome):
    if getattr(request, "_bot_monitor_meta", None) is None:
        return

    if outcome in VALID_OUTCOMES:
        request._bot_monitor_outcome = outcome


def outcome_for_response(request, response):
    if response.status_code >= 500:
        return "server_error"

    outcome = getattr(request, "_bot_monitor_outcome", "unknown")
    return outcome if outcome in VALID_OUTCOMES else "unknown"


def get_outcome_counts():
    from .models import RequestObservation

    return list(
        RequestObservation.objects.filter(
            received_at__gte=timezone.now() - timedelta(hours=24)
        )
        .values("action", "outcome")
        .annotate(total=Count("pk"))
        .order_by("action", "outcome")
    )


def get_account_outcome_counts():
    from django.db.models import Q
    from .models import RequestObservation

    return list(
        RequestObservation.objects.filter(
            received_at__gte=timezone.now() - timedelta(hours=24)
        )
        .values("user_id")
        .annotate(
            total=Count("pk"),
            accepted=Count(
                "pk",
                filter=Q(outcome__in=[
                    "accepted",
                    "arena_claimed",
                    "fishing_success",
                    "fishing_failed",
                ]),
            ),
            rejected=Count(
                "pk",
                filter=Q(outcome__in=[
                    "rejected",
                    "cooldown_rejected",
                    "already_finished",
                    "too_early",
                    "expired",
                ]),
            ),
            cooldown=Count(
                "pk", filter=Q(outcome="cooldown_rejected")
            ),
            duplicate=Count(
                "pk", filter=Q(outcome="already_finished")
            ),
            too_early=Count(
                "pk", filter=Q(outcome="too_early")
            ),
            unknown=Count(
                "pk", filter=~Q(outcome__in=VALID_OUTCOMES - {"unknown"})
            ),
            errors=Count(
                "pk", filter=Q(outcome="server_error")
            ),
        )
        .order_by("-total", "user_id")[:100]
    )


def model_readiness():
    # 現在の実環境ログはシミュレーションの特徴量と互換ではない。
    # 観測件数が増えても互換性が保証されるまでは推論しない。
    return {
        "status": "INCOMPATIBLE_SCHEMA",
        "inference_allowed": False,
        "automatic_ban": False,
        "missing": (
            "validated_feature_adapter",
            "complete_observation_windows",
            "verified_asset_and_action_features",
            "real_world_validation",
        ),
    }
