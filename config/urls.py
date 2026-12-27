from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from apps.accounts.views import background_image_view

from .views import (
    admin_mode_login,
    admin_mode_logout,
    admin_panel,
    admin_authorized_user_add,
    admin_authorized_user_remove,
    admin_access_history,
    admin_change_history,
    admin_player_edit,
    admin_player_detail,
    admin_ban_player,
    admin_unban_player,
    admin_support_chat,
    admin_delete_account,
    again,
    claim_reincarnation_exp,
    home,
    player_search,
    player_detail,
    admin_server_announcement,
    server_announcement_api,
)

urlpatterns = [
    path("admin-panel/bot-monitor/", include("apps.anti_bot.urls")),
    path("achievements/", include("apps.achievements.urls")),
    path("raid/", include("apps.raid.urls")),
    path('admin/', admin.site.urls),

    path('', home, name='home'),

    path(
        "media/user_backgrounds/<str:filename>",
        background_image_view,
        name="user_background_image",
    ),

    path(
        'player_search/',
        player_search,
        name='player_search',
    ),

    path(
        "player/<int:character_id>/",
        player_detail,
        name="player_detail",
    ),

    path(
        'admin_panel/',
        admin_panel,
        name='admin_panel',
    ),

    path(
        'admin-mode/history/',
        admin_access_history,
        name='admin_access_history',
    ),
    path(
    'admin-mode/change-history/',
    admin_change_history,
    name='admin_change_history',
    ),
    path(
    "admin-panel/authorized-users/add/",
    admin_authorized_user_add,
    name="admin_authorized_user_add",
    ),
    path(
    "admin-panel/player/<int:character_id>/messages/",
    admin_support_chat,
    name="admin_support_chat",
    ),
    path(
    "admin-panel/authorized-users/<int:authorization_id>/remove/",
    admin_authorized_user_remove,
    name="admin_authorized_user_remove",
    ),
    # 管理者モードログイン
    path(
        'admin_mode_login/',
        admin_mode_login,
        name='admin_mode_login',
    ),

    path(
        'again/',
        again,
        name='again',
    ),
    path("again/claim-exp/", claim_reincarnation_exp, name="claim_reincarnation_exp"),
    path(
    "admin-panel/player/<int:character_id>/",
    admin_player_detail,
    name="admin_player_detail",
    ),

    path(
        "admin-panel/player/<int:character_id>/ban/",
        admin_ban_player,
        name="admin_ban_player",
    ),

    path(
        "admin-panel/player/<int:character_id>/unban/",
        admin_unban_player,
        name="admin_unban_player",
    ),
    path(
        "admin-panel/player/<int:character_id>/delete/",
        admin_delete_account,
        name="admin_delete_account",
    ),
    path(
        'admin-panel/player/<int:character_id>/edit/',
        admin_player_edit,
        name='admin_player_edit',
    ),

    path(
        'admin-mode/logout/',
        admin_mode_logout,
        name='admin_mode_logout',
    ),

        # サーバー告知管理
    path(
        "admin-panel/server-announcement/",
        admin_server_announcement,
        name="admin_server_announcement",
    ),

    # サーバー告知取得API
    path(
        "api/server-announcement/",
        server_announcement_api,
        name="server_announcement_api",
    ),

    # SNS
    path('sns/', include('apps.sns.urls')),

    # Qhymiaアカウント
    path('', include('apps.accounts.urls')),

    # Googleログインなど django-allauth
    path('accounts/', include('allauth.urls')),

    # 戦闘画面
    path('battle/', include('apps.battle.urls')),

    # SHOP画面
    path('shop/', include('apps.shop.urls')),

    # Inventory画面
    path('inventory/', include('apps.inventory.urls')),

    # Payment
    path('payment/', include('apps.payment.urls')),

    # Open Chat
    path('chat/', include('apps.chat.urls')),
        # ミニゲーム
    path('game/', include('apps.game.urls')),

    # 神域戦
    path(
        "divine-field/",
        include("apps.divine_field.urls"),
    ),
]

if settings.DEBUG:
    # 背景画像は専用ビューで配信し、開発用公開配信はSNS画像に限定する。
    urlpatterns += static(
        f"{settings.MEDIA_URL.rstrip('/')}/sns/",
        document_root=settings.MEDIA_ROOT / "sns",
    )
