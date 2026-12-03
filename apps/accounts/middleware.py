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

        if (
            player_ban.is_active
            and player_ban.expires_at <= timezone.now()
        ):

            player_ban.is_active = False

            player_ban.save(
                update_fields=[
                    "is_active",
                ]
            )

            return self.get_response(request)

        # ========================================
        # BAN中
        # ========================================

        if player_ban.is_currently_banned():

            return redirect(
                "accounts:banned"
            )

        return self.get_response(request)