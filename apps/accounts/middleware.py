from django.shortcuts import redirect
from django.utils import timezone

from .models import PlayerBan


class PlayerBanMiddleware:

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):

        # ========================================
        # 未ログインユーザーは対象外
        # ========================================

        if not request.user.is_authenticated:
            return self.get_response(request)

        # ========================================
        # BAN中でもアクセス可能なURL
        # ========================================

        allowed_paths = (
        "/banned/",
        "/chat/support/",
        "/logout/",
        "/accounts/logout/",
        "/static/",
        "/media/",
        )

        if request.path.startswith(
            allowed_paths
        ):
            return self.get_response(request)

        # ========================================
        # BAN情報取得
        # ========================================

        try:
            player_ban = request.user.player_ban

        except PlayerBan.DoesNotExist:
            player_ban = None

        if player_ban is None:
            return self.get_response(request)

        # ========================================
        # BAN期限切れ
        # ========================================

        now = timezone.now()

        if (
            player_ban.is_active
            and player_ban.expires_at is not None
            and player_ban.expires_at <= now
        ):
            updated = PlayerBan.objects.filter(
                pk=player_ban.pk,
                is_active=True,
                expires_at__lte=now,
            ).update(is_active=False)

            if updated:
                return self.get_response(request)

            # The suspension may have been changed concurrently.
            player_ban = PlayerBan.objects.filter(
                user_id=request.user.pk,
            ).first()

            if player_ban is None:
                return self.get_response(request)

        # ========================================
        # BAN中
        # ========================================

        if player_ban.is_currently_banned():

            return redirect(
                "accounts:banned"
            )

        return self.get_response(request)