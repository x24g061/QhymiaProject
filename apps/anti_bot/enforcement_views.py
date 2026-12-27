from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods

from apps.accounts.models import (
    AdminModeAuthorizedUser,
    PlayerBan,
)

from .enforcement import (
    EnforcementError,
    LEVEL_NAMES,
    change_level,
    get_enforcement_state,
)

from .live_observation import JST
from .models import BotEnforcementEvent, ShadowAssessment
from .shadow_service import MODEL_SHA256, shadow_enabled


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
@csrf_protect
def enforcement_detail(request, user_id):
    from config.views import is_admin_mode_active

    if not request.user.is_active or not is_admin_mode_active(request):
        return HttpResponseForbidden("管理者権限が必要です。")

    target = get_object_or_404(
        get_user_model(),
        pk=user_id,
    )

    protected = (
        target.pk == request.user.pk
        or AdminModeAuthorizedUser.objects.filter(
            user=target,
        ).exists()
    )

    error = None
    status = 200

    if request.method == "POST":
        if protected:
            return HttpResponseForbidden(
                "管理者アカウントへの処罰は禁止されています。"
            )

        try:
            change_level(
                actor=request.user,
                target=target,
                level=int(request.POST["level"]),
                reason=request.POST.get("reason", ""),
                evidence=request.POST.get("evidence", ""),
                expected_event_id=int(
                    request.POST["expected_event_id"]
                ),
                expected_level=int(
                    request.POST["expected_level"]
                ),
                confirmed=(
                    request.POST.get("confirmed") == "yes"
                ),
            )

        except EnforcementError as exc:
            error = str(exc)
            status = 400

        except (ValueError, KeyError):
            error = "入力内容が正しくありません。"
            status = 400

        else:
            return redirect(
                "anti_bot:enforcement",
                user_id=target.pk,
            )

    state = get_enforcement_state(target.pk)

    ban = PlayerBan.objects.filter(
        user=target,
    ).first()

    assessment = None

    if shadow_enabled():
        today = timezone.now().astimezone(JST).date()

        assessment = ShadowAssessment.objects.filter(
            user=target,
            model_sha256=MODEL_SHA256,
            window_end__gte=today - timedelta(days=1),
            window_end__lte=today,
        ).first()

    history = BotEnforcementEvent.objects.filter(
        user=target,
    ).select_related("warning_receipt").order_by("-pk")[:50]

    return render(
        request,
        "anti_bot/enforcement.html",
        {
            "target": target,
            "state": state,
            "levels": LEVEL_NAMES.items(),
            "history": history,
            "assessment": assessment,
            "protected": protected,
            "active_ban": (
                ban if ban and ban.is_currently_banned()
                else None
            ),
            "error": error,
        },
        status=status,
    )
