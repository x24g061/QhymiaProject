from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods

from .warnings import (
    WarningError,
    acknowledge_warning,
    get_pending_warning,
)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
@csrf_protect
def warning_detail(request):
    error = None
    status = 200

    if request.method == "POST":
        try:
            acknowledge_warning(
                request.user,
                int(request.POST["event_id"]),
            )

        except (WarningError, ValueError, KeyError):
            error = "警告の情報が変更されました。再確認してください。"
            status = 400

        else:
            return redirect("anti_bot:warning")

    return render(
        request,
        "anti_bot/warning.html",
        {
            "warning": get_pending_warning(request.user.pk),
            "error": error,
        },
        status=status,
    )
