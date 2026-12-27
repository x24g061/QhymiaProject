from .warnings import get_pending_warning


def bot_warning_notice(request):
    user = getattr(request, "user", None)

    if user is None or not user.is_authenticated:
        return {"bot_warning_pending": False}

    if request.path.startswith("/banned/"):
        return {"bot_warning_pending": False}

    return {
        "bot_warning_pending": (
            get_pending_warning(user.pk) is not None
        ),
    }
