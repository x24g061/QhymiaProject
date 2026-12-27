from apps.anti_bot.outcomes import (
    get_outcome_counts,
    get_account_outcome_counts,
    model_readiness,
)
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db.models import Count, F, Max, Q
from django.http import HttpResponseForbidden
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .models import RequestObservation, ShadowAssessment
from .shadow_service import shadow_enabled, MODEL_SHA256
from .live_observation import JST


@never_cache
@login_required
@require_GET
def monitor_dashboard(request):
    from config.views import is_admin_mode_active

    if not is_admin_mode_active(request):
        return HttpResponseForbidden(
            "管理者権限が必要です。"
        )

    since = timezone.now() - timedelta(hours=24)

    observations = RequestObservation.objects.filter(
        received_at__gte=since,
    )

    rows = list(
        observations
        .values(
            "user_id",
            account_name=F("user__user_id"),
        )
        .annotate(
            requests=Count("id"),
            http_errors=Count(
                "id",
                filter=Q(http_status__gte=400),
            ),
            exploration=Count(
                "id",
                filter=Q(action="exploration"),
            ),
            arena=Count(
                "id",
                filter=Q(action="arena"),
            ),
            fishing=Count(
                "id",
                filter=Q(action__startswith="fishing_"),
            ),
            market=Count(
                "id",
                filter=Q(action__startswith="market_"),
            ),
            last_seen=Max("received_at"),
        )
        .order_by("-requests", "user_id")[:100]
    )

    shadow_active = shadow_enabled()
    shadow_rows = []

    if shadow_active:
        today = timezone.now().astimezone(JST).date()
        shadow_rows = list(
            ShadowAssessment.objects
            .filter(
                window_end__gte=today - timedelta(days=1),
                window_end__lte=today,
                model_sha256=MODEL_SHA256,
            )
            .select_related("user")
            .order_by(
                F("score").desc(nulls_last=True),
                "user_id",
            )[:100]
        )

    return render(
        request,
        "anti_bot/dashboard.html",
        dict({
            "rows": rows,
            "shadow_active": shadow_active,
            "shadow_rows": shadow_rows,
            "enabled": getattr(
                settings, "BOT_MONITOR_ENABLED", False
            ),
            "since": since,
        }, outcome_counts=get_outcome_counts(), account_outcomes=get_account_outcome_counts(), model_readiness=model_readiness()),
    )
