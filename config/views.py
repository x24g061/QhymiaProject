from uuid import uuid4

from django.contrib import messages

from django.contrib.auth.decorators import login_required

from django.shortcuts import render, redirect, get_object_or_404
from django.conf import settings

from django.db import transaction

from datetime import timedelta

from django.utils import timezone

from django.db.models import Count, Q

from apps.accounts.models import (
    Character,
    User,
    AdminModeAccessLog,
    AdminChangeLog,
    AdminModeAuthorizedUser,
    PlayerBan,
)
from apps.accounts.growth import (
    MAX_LEVEL,
    MAX_OVERFLOW_EXP,
    REINCARNATION_EXP_CLAIM_COST,
    REINCARNATION_EXP_CLAIM_MAX_LEVEL,
    apply_character_exp,
    clear_pending_reincarnation_exp,
    enforce_character_exp_limits,
    next_reincarnation_points,
)

from apps.chat.models import (
    AdminSupportConversation,
    AdminSupportMessage,
    DirectConversation,
    DirectMessage,
    DirectChatFavorite,
)

from apps.sns.models import Post

from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_protect

from apps.battle.models import ArenaFloor, ArenaState

from apps.battle.arena_services import (
    get_arena_home_context,
    get_arena_state,
)
from apps.battle.engine.character_stats import (
    get_character_attribute_values,
    get_character_battle_status,
)

from apps.battle.progression import (
    MAX_EXPLORATION_FLOOR,
    get_max_unlocked_floor,
)

import random

from apps.inventory.models import (
    Equipment,
    OwnedEquipment,
    Item,
    InventoryItem,
)

from apps.inventory.enhancement import get_storable_equipment_battle_power

from apps.inventory.boosts import (
    get_active_boosts,
)

# ========================================
# ADMIN MODE 権限確認
# ========================================

def is_admin_authorized(user):

    if not user.is_authenticated:
        return False

    return (
        AdminModeAuthorizedUser.objects
        .filter(
            user=user
        )
        .exists()
    )


def is_admin_mode_active(request):

    return (
        request.session.get(
            "admin_mode",
            False,
        )
        and
        is_admin_authorized(
            request.user
        )
    )

# ========================================

# プレイヤー検索 / 管理者コマンド入口

# ========================================

@login_required
def player_search(request):

    if request.method != "POST":
        return redirect("home")

    query = request.POST.get(
        "query",
        "",
    ).strip()

    if not query:
        messages.error(
            request,
            "検索内容を入力してください。",
        )
        return redirect("home")


    # ========================================
    # 管理者モード起動コマンド
    # ========================================

    if query == "/admin":

        if not is_admin_authorized(
            request.user
        ):

            request.session[
                "admin_mode"
            ] = False

            messages.error(
                request,
                "このアカウントには管理者権限がありません。",
            )

            return redirect(
                "home"
            )

        return redirect(
            "admin_mode_login"
        )


    # 管理者モード解除コマンド
    if query == "/adminoff":

        request.session[
            "admin_mode"
        ] = False

        messages.success(
            request,
            "管理者モードを解除しました。",
        )

        return redirect(
            "home"
        )


    # 通常のプレイヤー検索

    character = Character.objects.filter(

        name__iexact=query

    ).first()



    if character is None:

        messages.error(

            request,

            "プレイヤーが見つかりませんでした。",

        )

        return redirect("home")



    # ========================================
    # 検索したプレイヤーのプロフィールへ移動
    # ========================================

    return redirect(
        "player_detail",
        character_id=character.pk,
    )

@login_required
def player_detail(
    request,
    character_id,
):
    from apps.achievements.services import (
        get_public_title,
    )

    character = get_object_or_404(
        Character.objects.select_related(
            "user",
        ),
        pk=character_id,
    )

    attribute = (
        character.get_main_attribute()
    )

    attribute_values = get_character_attribute_values(character)

    main_attribute_value = (
        attribute_values.get(
            attribute,
            None,
        )
    )


    # ========================================
    # 個人チャット
    # ========================================

    target_user = character.user

    is_self_profile = (
        target_user.pk
        == request.user.pk
    )


    is_chat_favorite = False

    if not is_self_profile:

        is_chat_favorite = (
            DirectChatFavorite.objects
            .filter(
                user=request.user,
                favorite_user=target_user,
            )
            .exists()
        )


    return render(
        request,
        "profile.html",
        {
            "character":
                character,

            "battle_status": get_character_battle_status(character),

            "is_other_profile":
                True,

            "equipped_title":
                get_public_title(
                    character
                ),

            "main_attribute_value":
                main_attribute_value,

            "target_user":
                target_user,

            "is_self_profile":
                is_self_profile,

            "is_chat_favorite":
                is_chat_favorite,
        },
    )

# ========================================

# 管理者モード認証

# ========================================

@login_required

def admin_mode_login(request):
    # ========================================
    # 管理者許可ユーザー確認
    # ========================================

    if not is_admin_authorized(
        request.user
    ):

        request.session[
            "admin_mode"
        ] = False

        messages.error(
            request,
            "このアカウントには管理者権限がありません。",
        )

        return redirect(
            "home"
        )

    if request.method == "POST":

        password = request.POST.get(

            "password",

            "",

        )



        if password == settings.ADMIN_MODE_PASSWORD:

            request.session["admin_mode"] = True

            character = getattr(
                request.user,
                "character",
                None,
            )

            AdminModeAccessLog.objects.create(
                user=request.user,
                account_id=request.user.user_id,
                character_name=(
                    character.name
                    if character
                    else ""
                ),
            )


            messages.success(

                request,

                "管理者モードを有効にしました。",

            )



            return redirect("home")



        messages.error(

            request,

            "管理者パスワードが違います。",

        )



    return render(

        request,

        "admin_mode_login.html",

    )



@login_required
def admin_panel(request):

    # ========================================
    # ADMIN MODE確認
    # ========================================

    if not is_admin_mode_active(
        request
    ):

        request.session[
            "admin_mode"
        ] = False

        messages.error(
            request,
            "管理者モードを有効にしてください。",
        )

        return redirect(
            "home"
        )


    # 検索文字列
    query = request.GET.get(
        "q",
        "",
    ).strip()


    characters = (
    Character.objects
    .select_related(
        "user",
        "arena_state",
    )
    .annotate(
        support_unread_count=Count(
            "user__admin_support_conversation__messages",
            filter=Q(
                user__admin_support_conversation__messages__sender_type="player",
                user__admin_support_conversation__messages__is_read_by_admin=False,
            ),
        )
    )
    .order_by("name")
)





    # 名前で部分一致検索

    if query:

        characters = characters.filter(

            name__icontains=query

        )



    posts = (
        Post.objects
        .select_related(
            "user",
            "user__character",
        )
        .order_by("-created_at")
    )

    admin_access_logs = (
        AdminModeAccessLog.objects
        .select_related("user")
        .order_by("-activated_at")[:15]
    )

    admin_change_logs = (
        AdminChangeLog.objects
        .select_related(
            "user",
            "target_character",
        )
        .order_by("-created_at")[:15]
    )

    admin_authorized_users = (
        AdminModeAuthorizedUser.objects
        .select_related(
            "user",
            "added_by",
        )
        .order_by(
            "user__user_id"
        )
    )


    # レイドボス管理情報
    from apps.raid.models import RaidBoss
    from apps.raid.services import get_active_raid
    from apps.raid.part_effects import is_core_unlocked

    raid_boss = RaidBoss.objects.filter(
        code="acherodia",
        is_enabled=True,
    ).first()

    from apps.raid.activity_services import (
        get_active_player_count,
        get_peak_activity_snapshot,
    )
    from apps.raid.hp_services import calculate_raid_hp

    raid_current_players = 0
    raid_peak_snapshot = None
    raid_hp_preview = None
    raid_hp_error = None

    if raid_boss:
        raid_now = timezone.now()
        raid_current_players = get_active_player_count(now=raid_now)
        raid_peak_snapshot = get_peak_activity_snapshot(now=raid_now)

        try:
            raid_hp_preview = calculate_raid_hp(
                raid_boss, now=raid_now
            )
        except ValueError as exc:
            raid_hp_error = str(exc)

    active_raid = get_active_raid()

    raid_participant_count = (
        active_raid.participants.count()
        if active_raid else 0
    )

    return render(
        request,
        "admin_panel.html",
        {
            "raid_boss": raid_boss,
            "raid_current_players": raid_current_players,
            "raid_peak_snapshot": raid_peak_snapshot,
            "raid_hp_preview": raid_hp_preview,
            "raid_hp_error": raid_hp_error,

            "active_raid": active_raid,
            "raid_core_unlocked": (
                is_core_unlocked(active_raid)
                if active_raid else False
            ),
            "raid_participant_count": raid_participant_count,

            "characters":
                characters,

            "query":
                query,

            "posts":
                posts,

            "admin_access_logs":
                admin_access_logs,

            "admin_change_logs":
                admin_change_logs,

            "admin_authorized_users":
                admin_authorized_users,

            "server_announcement":
                ServerAnnouncement.objects.filter(pk=1).first(),
        },
    )

@login_required
def admin_support_chat(
    request,
    character_id,
):

    if not is_admin_mode_active(request):

        messages.error(
            request,
            "管理者モードを有効にしてください。",
        )

        return redirect("home")

    character = get_object_or_404(
        Character.objects.select_related("user"),
        pk=character_id,
    )

    conversation, _ = (
        AdminSupportConversation.objects
        .get_or_create(
            user=character.user,
        )
    )

    # プレイヤーから届いたメッセージを既読にする
    (
        conversation.messages
        .filter(
            sender_type="player",
            is_read_by_admin=False,
        )
        .update(
            is_read_by_admin=True,
        )
    )

    support_messages = (
        conversation.messages
        .select_related("sender")
        .order_by("created_at")
    )

    return render(
        request,
        "support_chat.html",
        {
            "conversation":
                conversation,

            "support_messages":
                support_messages,

            "target_character":
                character,

            "target_user":
                character.user,

            "is_admin_support":
                True,
        },
    )
@login_required
@require_POST
def admin_authorized_user_add(request):

    # ========================================
    # ADMIN MODE確認
    # ========================================

    if not is_admin_mode_active(
        request
    ):

        request.session[
            "admin_mode"
        ] = False

        messages.error(
            request,
            "管理者モードを有効にしてください。",
        )

        return redirect(
            "home"
        )


    # ========================================
    # 追加するアカウントID
    # ========================================

    user_id = request.POST.get(
        "user_id",
        "",
    ).strip()


    if not user_id:

        messages.error(
            request,
            "追加するプレイヤーIDを入力してください。",
        )

        return redirect(
            "admin_panel"
        )


    # ========================================
    # ユーザー取得
    # ========================================

    target_user = (
        User.objects
        .filter(
            user_id__iexact=user_id
        )
        .first()
    )


    if target_user is None:

        messages.error(
            request,
            "指定されたプレイヤーIDは存在しません。",
        )

        return redirect(
            "admin_panel"
        )


    # ========================================
    # 管理者許可登録
    # ========================================

    authorization, created = (
        AdminModeAuthorizedUser.objects
        .get_or_create(
            user=target_user,
            defaults={
                "added_by":
                    request.user,
            },
        )
    )


    if created:

        messages.success(
            request,
            (
                f"{target_user.user_id}を"
                "ADMIN MODE許可ユーザーに追加しました。"
            ),
        )

    else:

        messages.info(
            request,
            (
                f"{target_user.user_id}は"
                "すでに許可されています。"
            ),
        )


    return redirect(
        "admin_panel"
    )


@login_required
@require_POST
def admin_authorized_user_remove(
    request,
    authorization_id,
):

    # ========================================
    # ADMIN MODE確認
    # ========================================

    if not is_admin_mode_active(
        request
    ):

        request.session[
            "admin_mode"
        ] = False

        messages.error(
            request,
            "管理者モードを有効にしてください。",
        )

        return redirect(
            "home"
        )


    authorization = get_object_or_404(
        AdminModeAuthorizedUser.objects
        .select_related(
            "user"
        ),
        pk=authorization_id,
    )


    # ========================================
    # 自分自身の権限削除は禁止
    # ========================================

    if (
        authorization.user_id
        == request.user.pk
    ):

        messages.error(
            request,
            "現在操作中の自分自身の管理者権限は削除できません。",
        )

        return redirect(
            "admin_panel"
        )


    removed_user_id = (
        authorization.user.user_id
    )

    authorization.delete()


    messages.success(
        request,
        (
            f"{removed_user_id}の"
            "ADMIN MODE権限を削除しました。"
        ),
    )


    return redirect(
        "admin_panel"
    )
@login_required
def admin_player_detail(
    request,
    character_id,
):

    # ========================================
    # ADMIN MODE確認
    # ========================================

    if not is_admin_mode_active(
        request
    ):

        messages.error(
            request,
            "管理者モードを有効にしてください。",
        )

        return redirect(
            "home"
        )


    # ========================================
    # プレイヤー取得
    # ========================================

    character = get_object_or_404(
        Character.objects.select_related(
            "user",
            "arena_state",
        ),
        pk=character_id,
    )

    player_ban = getattr(
        character.user,
        "player_ban",
        None,
    )

    is_banned = (
        player_ban is not None
        and player_ban.is_currently_banned()
    )

    return render(
        request,
        "admin_player_detail.html",
        {
            "character": character,
            "player_ban": player_ban,
            "is_banned": is_banned,
        },
    )

@login_required
@require_POST
def admin_ban_player(
    request,
    character_id,
):

    # ========================================
    # ADMIN MODE確認
    # ========================================

    if not is_admin_mode_active(request):

        messages.error(
            request,
            "管理者モードを有効にしてください。",
        )

        return redirect("home")

    # ========================================
    # 対象プレイヤー取得
    # ========================================

    character = get_object_or_404(
        Character.objects.select_related("user"),
        pk=character_id,
    )

    target_user = character.user

    # ========================================
    # 自分自身はBAN不可
    # ========================================

    if target_user.pk == request.user.pk:

        messages.error(
            request,
            "現在操作中のアカウント自身はBANできません。",
        )

        return redirect(
            "admin_player_detail",
            character_id=character.pk,
        )

    # ========================================
    # 入力取得
    # ========================================

    reason = request.POST.get(
        "reason",
        "",
    ).strip()

    days_raw = request.POST.get(
        "ban_days",
        "",
    ).strip()

    # ========================================
    # BAN理由チェック
    # ========================================

    if not reason:

        messages.error(
            request,
            "BAN理由を入力してください。",
        )

        return redirect(
            "admin_player_detail",
            character_id=character.pk,
        )

    # ========================================
    # BAN日数チェック
    # ========================================

    try:
        ban_days = int(days_raw)

    except (TypeError, ValueError):

        messages.error(
            request,
            "BAN日数は1〜30日の整数で入力してください。",
        )

        return redirect(
            "admin_player_detail",
            character_id=character.pk,
        )

    if not 1 <= ban_days <= 30:

        messages.error(
            request,
            "BANできる期間は1〜30日です。",
        )

        return redirect(
            "admin_player_detail",
            character_id=character.pk,
        )

    # ========================================
    # BAN期間
    # ========================================

    now = timezone.now()

    expires_at = (
        now
        + timedelta(days=ban_days)
    )

    # ========================================
    # BAN登録
    # ========================================

    with transaction.atomic():

        target_user = type(target_user).objects.select_for_update().get(
            pk=target_user.pk,
        )

        existing_ban = PlayerBan.objects.select_for_update().filter(
            user=target_user,
        ).first()

        if (
            existing_ban is not None
            and existing_ban.source == "anti_bot"
            and existing_ban.is_currently_banned()
        ):
            messages.error(
                request,
                "BOT対策による停止はBOT処罰管理から変更してください。",
            )
            return redirect(
                "admin_player_detail",
                character_id=character.pk,
            )

        PlayerBan.objects.update_or_create(
            user=target_user,
            defaults={
                "source": "manual",
                "reason": reason,
                "banned_at": now,
                "expires_at": expires_at,
                "is_active": True,
                "banned_by": request.user,
                "lifted_at": None,
            },
        )

        admin_character = getattr(
            request.user,
            "character",
            None,
        )

        AdminChangeLog.objects.create(
            user=request.user,

            account_id=request.user.user_id,

            character_name=(
                admin_character.name
                if admin_character
                else ""
            ),

            target_character=character,

            target_character_name=character.name,

            action_type="player_update",

            changes={
                "player_ban": {
                    "label": "プレイヤーBAN",
                    "before": "BANなし",
                    "after": (
                        f"{ban_days}日間 / "
                        f"理由: {reason}"
                    ),
                }
            },
        )

    messages.success(
        request,
        (
            f"{character.name}を"
            f"{ban_days}日間BANしました。"
        ),
    )

    return redirect(
        "admin_player_detail",
        character_id=character.pk,
    )
@login_required
@require_POST
def admin_unban_player(
    request,
    character_id,
):

    # ========================================
    # ADMIN MODE確認
    # ========================================

    if not is_admin_mode_active(request):

        messages.error(
            request,
            "管理者モードを有効にしてください。",
        )

        return redirect("home")

    character = get_object_or_404(
        Character.objects.select_related("user"),
        pk=character_id,
    )

    player_ban = getattr(
        character.user,
        "player_ban",
        None,
    )

    if (
        player_ban is None
        or not player_ban.is_currently_banned()
    ):

        messages.error(
            request,
            "このプレイヤーは現在BANされていません。",
        )

        return redirect(
            "admin_player_detail",
            character_id=character.pk,
        )

    with transaction.atomic():

        target_user = type(character.user).objects.select_for_update().get(
            pk=character.user_id,
        )

        player_ban = PlayerBan.objects.select_for_update().filter(
            user=target_user,
        ).first()

        if player_ban is None or not player_ban.is_currently_banned():
            messages.error(
                request,
                "有効なBANはありません。",
            )
            return redirect(
                "admin_player_detail",
                character_id=character.pk,
            )

        if player_ban.source == "anti_bot":
            messages.error(
                request,
                "BOT対策による停止はBOT処罰管理から解除してください。",
            )
            return redirect(
                "admin_player_detail",
                character_id=character.pk,
            )

        player_ban.is_active = False
        player_ban.lifted_at = timezone.now()

        player_ban.save(
            update_fields=[
                "is_active",
                "lifted_at",
            ]
        )

        admin_character = getattr(
            request.user,
            "character",
            None,
        )

        AdminChangeLog.objects.create(
            user=request.user,

            account_id=request.user.user_id,

            character_name=(
                admin_character.name
                if admin_character
                else ""
            ),

            target_character=character,

            target_character_name=character.name,

            action_type="player_update",

            changes={
                "player_ban": {
                    "label": "BAN解除",
                    "before": "BAN中",
                    "after": "解除済み",
                }
            },
        )

    messages.success(
        request,
        f"{character.name}のBANを解除しました。",
    )

    return redirect(
        "admin_player_detail",
        character_id=character.pk,
    )
@login_required
@require_POST
def admin_delete_account(
    request,
    character_id,
):

    # ========================================
    # ADMIN MODE確認
    # ========================================

    if not is_admin_mode_active(
        request
    ):

        messages.error(
            request,
            "管理者モードを有効にしてください。",
        )

        return redirect(
            "home"
        )


    # ========================================
    # 削除対象取得
    # ========================================

    character = get_object_or_404(
        Character.objects.select_related(
            "user"
        ),
        pk=character_id,
    )

    target_user = character.user


    # ========================================
    # 自分自身は削除不可
    # ========================================

    if (
        target_user.pk
        == request.user.pk
    ):

        messages.error(
            request,
            "現在操作中のアカウント自身は削除できません。",
        )

        return redirect(
            "admin_player_detail",
            character_id=character.pk,
        )


    target_name = (
        character.name
    )

    target_account_id = (
        target_user.user_id
    )

    target_email = (
        target_user.email
    )


    # ========================================
    # 削除処理
    # ========================================

    with transaction.atomic():

        admin_character = getattr(
            request.user,
            "character",
            None,
        )


        # ====================================
        # 管理者変更履歴
        # ====================================

        AdminChangeLog.objects.create(
            user=request.user,

            account_id=
                request.user.user_id,

            character_name=(
                admin_character.name
                if admin_character
                else ""
            ),

            target_character=
                character,

            target_character_name=
                target_name,

            action_type=
                "player_update",

            changes={
                "account_delete": {
                    "label":
                        "アカウント削除",

                    "before": (
                        f"{target_account_id} "
                        f"({target_email})"
                    ),

                    "after":
                        "削除済み",
                }
            },
        )


        # ====================================
        # User削除
        # ====================================
        #
        # User → Character はCASCADEなので
        # キャラクターも同時に削除される
        # ====================================

        target_user.delete()


    messages.success(
        request,
        (
            f"{target_name}の"
            "アカウントを削除しました。"
        ),
    )


    return redirect(
        "admin_panel"
    )
@login_required
def admin_access_history(request):

    # 管理者モードでなければ入れない
    if not is_admin_mode_active(request):
        messages.error(
            request,
            "管理者モードを有効にしてください。",
        )
        return redirect("home")

    admin_access_logs = (
        AdminModeAccessLog.objects
        .select_related("user")
        .order_by("-activated_at")[:100]
    )

    return render(
        request,
        "admin_access_history.html",
        {
            "admin_access_logs": admin_access_logs,
        },
    )



@login_required
def admin_change_history(request):

    # 管理者モードでなければ入れない
    if not is_admin_mode_active(request):
        messages.error(
            request,
            "管理者モードを有効にしてください。",
        )
        return redirect("home")

    admin_change_logs = (
        AdminChangeLog.objects
        .select_related(
            "user",
            "target_character",
        )
        .order_by("-created_at")[:100]
    )

    return render(
        request,
        "admin_change_history.html",
        {
            "admin_change_logs": admin_change_logs,
        },
    )



@login_required
@transaction.atomic
def admin_player_edit(request, character_id):

    # 管理者モードでなければ拒否
    if not is_admin_mode_active(request):
        messages.error(
            request,
            "管理者モードを有効にしてください。",
        )
        return redirect("home")

    character = Character.objects.filter(
        id=character_id
    ).first()

    if character is None:
        messages.error(
            request,
            "対象プレイヤーが見つかりません。",
        )
        return redirect("admin_panel")

    # ==============================================
    # 闘技場階層・回帰回数の専用編集
    # ==============================================
    if (
        request.method == "POST"
        and request.POST.get("edit_type") == "arena_reincarnation"
    ):
        try:
            new_floor = int(request.POST["arena_floor"])
            new_count = int(request.POST["reincarnation_count"])

            if not 1 <= new_floor <= 100:
                raise ValueError("闘技場階層は1～100階で指定してください。")

            if not 0 <= new_count <= 1000:
                raise ValueError("回帰回数は0～1000回で指定してください。")

            with transaction.atomic():
                # 変更前の階層を取得
                initial_floor = (
                    ArenaState.objects
                    .filter(character_id=character.pk)
                    .values_list("floor_id", flat=True)
                    .first()
                ) or 1

                # 対象階層をロック
                floors = {
                    floor.floor: floor
                    for floor in (
                        ArenaFloor.objects
                        .select_for_update()
                        .filter(floor__in={initial_floor, new_floor})
                        .order_by("floor")
                    )
                }

                if initial_floor not in floors or new_floor not in floors:
                    raise ValueError("指定された闘技場階層が存在しません。")

                # ArenaStateを最新の状態で取得
                state, _ = (
                    ArenaState.objects
                    .select_for_update()
                    .get_or_create(
                        character_id=character.pk,
                        defaults={
                            "floor_id": 1,
                            "current_hp": character.max_hp,
                            "current_mp": character.max_mp,
                        },
                    )
                )

                if state.floor_id != initial_floor:
                    raise ValueError(
                        "編集中に闘技場階層が変更されました。再試行してください。"
                    )

                locked_character = (
                    Character.objects
                    .select_for_update()
                    .get(pk=character.pk)
                )

                old_floor = state.floor_id
                old_count = locked_character.reincarnation_count

                changes = {}

                if old_floor != new_floor:
                    current_floor = floors[old_floor]

                    # 元の階のフロアマスターなら権限を解除
                    if current_floor.master_id == character.pk:
                        current_floor.master = None
                        current_floor.save(update_fields=["master"])

                        changes["arena_master"] = {
                            "label": "フロアマスター",
                            "before": "保持",
                            "after": "解除",
                        }

                    # 他階にマスター情報が残っていないか検証
                    if ArenaFloor.objects.filter(
                        master_id=character.pk
                    ).exists():
                        raise ValueError(
                            "別階層にフロアマスター情報が残っています。"
                        )

                    state.floor_id = new_floor
                    state.save(
                        update_fields=["floor", "updated_at"]
                    )

                    changes["arena_floor"] = {
                        "label": "闘技場階層",
                        "before": old_floor,
                        "after": new_floor,
                    }

                if old_count != new_count:
                    locked_character.reincarnation_count = new_count
                    locked_character.save(
                        update_fields=["reincarnation_count"]
                    )

                    changes["reincarnation_count"] = {
                        "label": "回帰回数",
                        "before": old_count,
                        "after": new_count,
                    }

                # 操作履歴も同じトランザクションで保存
                if changes:
                    admin_character = getattr(
                        request.user, "character", None
                    )

                    AdminChangeLog.objects.create(
                        user=request.user,
                        account_id=request.user.user_id,
                        character_name=(
                            admin_character.name
                            if admin_character else ""
                        ),
                        target_character=locked_character,
                        target_character_name=locked_character.name,
                        action_type="player_update",
                        changes=changes,
                    )

            messages.success(
                request,
                f"{character.name}の闘技場階層・回帰回数を更新しました。",
            )

        except (KeyError, TypeError, ValueError) as error:
            messages.error(
                request,
                f"更新できませんでした：{error}",
            )

        return redirect(
            "admin_player_edit",
            character_id=character.pk,
        )

    if request.method == "POST":
        character = Character.objects.select_for_update().get(pk=character.pk)

        # 装備付与はキャラクター情報の保存前に全件検証する。
        grant_equipment_ids = request.POST.getlist("grant_equipment_ids")

        # 旧形式の単一装備指定にも対応する。
        if not grant_equipment_ids:
            legacy_id = request.POST.get("grant_equipment_id")
            if legacy_id:
                grant_equipment_ids = [legacy_id]

        equipments_to_grant = []
        grant_powers = {}

        if grant_equipment_ids:
            try:
                grant_equipment_ids = list(dict.fromkeys(
                    int(pk) for pk in grant_equipment_ids
                ))

                grant_quantity = int(
                    request.POST.get("grant_quantity", 1)
                )
                grant_enhancement_level = int(
                    request.POST.get("grant_enhancement_level", 0)
                )

                if not 1 <= grant_quantity <= 100:
                    raise ValueError(
                        "装備の付与個数は1～100にしてください。"
                    )

                if grant_enhancement_level < 0:
                    raise ValueError(
                        "装備の強化値は0以上にしてください。"
                    )

                equipments_to_grant = list(
                    Equipment.objects
                    .select_related("item")
                    .filter(pk__in=grant_equipment_ids)
                )

                if len(equipments_to_grant) != len(grant_equipment_ids):
                    raise ValueError(
                        "存在しない装備が選択されています。"
                    )

                for equipment in equipments_to_grant:
                    grant_powers[equipment.pk] = (
                        get_storable_equipment_battle_power(
                            equipment.rank,
                            grant_enhancement_level,
                        )
                    )

            except (TypeError, ValueError) as error:
                messages.error(request, str(error))
                return redirect(
                    "admin_player_edit",
                    character_id=character.pk,
                )

        before_values = {
        "level": character.level,
        "exp": character.exp,
        "pending_reincarnation_exp": character.pending_reincarnation_exp,
        "gold": character.gold,
        "max_hp": character.max_hp,
        "max_mp": character.max_mp,

        "strength": character.strength,
        "intelligence": character.intelligence,
        "dexterity": character.dexterity,
        "agility": character.agility,
        "vitality": character.vitality,
        "luck": character.luck,

        "fire": character.fire,
        "water": character.water,
        "grass": character.grass,
        "rock": character.rock,
        "light": character.light,
        "dark": character.dark,
}

        try:
            character.level = int(
                request.POST.get(
                    "level",
                    character.level,
                )
            )

            character.exp = int(
                request.POST.get(
                    "exp",
                    character.exp,
                )
            )

            character.gold = int(
                request.POST.get(
                    "gold",
                    character.gold,
                )
            )

            character.max_hp = int(
                request.POST.get(
                    "max_hp",
                    character.max_hp,
                )
            )

            character.current_hp = min(
                character.current_hp,
                character.max_hp,
            )

            character.max_mp = int(
                request.POST.get(
                    "max_mp",
                    character.max_mp,
                )
            )

            character.current_mp = min(
                character.current_mp,
                character.max_mp,
            )

            character.strength = int(
                request.POST.get(
                    "strength",
                    character.strength,
                )
            )

            character.intelligence = int(
                request.POST.get(
                    "intelligence",
                    character.intelligence,
                )
            )

            character.dexterity = int(
                request.POST.get(
                    "dexterity",
                    character.dexterity,
                )
            )

            character.agility = int(
                request.POST.get(
                    "agility",
                    character.agility,
                )
            )

            character.vitality = int(
                request.POST.get(
                    "vitality",
                    character.vitality,
                )
            )

            character.luck = int(
                request.POST.get(
                    "luck",
                    character.luck,
                )
            )


# ========================================
# 属性値
# ========================================

            character.fire = int(
                request.POST.get(
                    "fire",
                    character.fire,
                )
            )

            character.water = int(
                request.POST.get(
                    "water",
                    character.water,
                )
            )

            character.grass = int(
                request.POST.get(
                    "grass",
                    character.grass,
                )
            )

            character.rock = int(
                request.POST.get(
                    "rock",
                    character.rock,
                )
            )

            character.light = int(
                request.POST.get(
                    "light",
                    character.light,
                )
            )

            character.dark = int(
                request.POST.get(
                    "dark",
                    character.dark,
                )
            )


            enforce_character_exp_limits(character)
            character.save()
            # =================================================
            # 管理者変更履歴
            # =================================================

            field_labels = {
            "level": "レベル",
            "exp": "EXP",
            "pending_reincarnation_exp": "持ち越しEXP",
            "gold": "所持Q",
            "max_hp": "最大HP",
            "max_mp": "最大MP",

            "strength": "STR",
            "intelligence": "INT",
            "dexterity": "DEX",
            "agility": "AGI",
            "vitality": "VIT",
            "luck": "LUK",

            "fire": "火属性",
            "water": "水属性",
            "grass": "草属性",
            "rock": "岩属性",
            "light": "光属性",
            "dark": "闇属性",
            }

            changes = {}

            for field_name, before_value in before_values.items():

                after_value = getattr(
                    character,
                    field_name,
                )

                if before_value != after_value:

                    changes[field_name] = {
                        "label": field_labels[field_name],
                        "before": before_value,
                        "after": after_value,
                    }

            if changes:

                admin_character = getattr(
                    request.user,
                    "character",
                    None,
                )

                AdminChangeLog.objects.create(
                    user=request.user,
                    account_id=request.user.user_id,
                    character_name=(
                        admin_character.name
                        if admin_character
                        else ""
                    ),
                    target_character=character,
                    target_character_name=character.name,
                    action_type="player_update",
                    changes=changes,
                )
            # =================================================
            # 装備複数付与
            # =================================================

            if equipments_to_grant:

                granted_equipment_names = []

                for equipment in equipments_to_grant:

                    battle_power = grant_powers[equipment.pk]

                    for _ in range(
                        grant_quantity
                    ):

                        OwnedEquipment.objects.create(
                            character=character,
                            equipment=equipment,
                            enhancement_level=(
                                grant_enhancement_level
                            ),
                            battle_power=battle_power,
                            is_equipped=False,
                        )


                    granted_equipment_names.append(
                        equipment.item.name
                    )


                # =============================================
                # 管理者変更履歴：装備一括付与
                # =============================================

                admin_character = getattr(
                    request.user,
                    "character",
                    None,
                )


                AdminChangeLog.objects.create(
                    user=request.user,
                    account_id=request.user.user_id,
                    character_name=(
                        admin_character.name
                        if admin_character
                        else ""
                    ),
                    target_character=character,
                    target_character_name=(
                        character.name
                    ),
                    action_type="equipment_grant",
                    changes={
                        "equipment": {
                            "label": "装備",
                            "before": "-",
                            "after": (
                                "、".join(
                                    granted_equipment_names
                                )
                            ),
                        },
                        "equipment_types": {
                            "label": "種類数",
                            "before": "-",
                            "after": (
                                len(
                                    granted_equipment_names
                                )
                            ),
                        },
                        "quantity": {
                            "label": "各装備の個数",
                            "before": "-",
                            "after": grant_quantity,
                        },
                        "enhancement_level": {
                            "label": "強化値",
                            "before": "-",
                            "after": (
                                f"+{grant_enhancement_level}"
                            ),
                        },
                    },
                )


            # =================================================
            # アイテム複数付与
            # =================================================

            grant_item_ids = request.POST.getlist(
                "grant_item_ids"
            )

            if grant_item_ids:

                grant_item_quantity = int(
                    request.POST.get(
                        "grant_item_quantity",
                        1,
                    )
                )


                if grant_item_quantity < 1:
                    raise ValueError(
                        "アイテムの付与個数は1以上にしてください。"
                    )

                if grant_item_quantity > 999:
                    raise ValueError(
                        "アイテムの付与個数は999以下にしてください。"
                    )


                # =============================================
                # 重複IDを除外
                # =============================================

                grant_item_ids = list(
                    dict.fromkeys(
                        grant_item_ids
                    )
                )


                items_to_grant = list(
                    Item.objects
                    .exclude(
                        category=(
                            Item.Category.EQUIPMENT
                        )
                    )
                    .filter(
                        id__in=grant_item_ids
                    )
                )


                # 装備アイテムや存在しないIDを弾く
                if (
                    len(items_to_grant)
                    != len(grant_item_ids)
                ):

                    raise ValueError(
                        "存在しない、または付与できない"
                        "アイテムが選択されています。"
                    )


                granted_item_names = []


                for item in items_to_grant:

                    inventory_item, created = (
                        InventoryItem.objects
                        .get_or_create(
                            character=character,
                            item=item,
                            defaults={
                                "quantity":
                                    grant_item_quantity,
                            },
                        )
                    )


                    if not created:

                        inventory_item.quantity += (
                            grant_item_quantity
                        )

                        inventory_item.save(
                            update_fields=[
                                "quantity",
                            ]
                        )


                    granted_item_names.append(
                        item.name
                    )


                # =============================================
                # 管理者変更履歴：アイテム一括付与
                # =============================================

                admin_character = getattr(
                    request.user,
                    "character",
                    None,
                )


                AdminChangeLog.objects.create(
                    user=request.user,
                    account_id=request.user.user_id,
                    character_name=(
                        admin_character.name
                        if admin_character
                        else ""
                    ),
                    target_character=character,
                    target_character_name=(
                        character.name
                    ),
                    action_type="item_grant",
                    changes={
                        "item": {
                            "label": "アイテム",
                            "before": "-",
                            "after": (
                                "、".join(
                                    granted_item_names
                                )
                            ),
                        },
                        "item_types": {
                            "label": "種類数",
                            "before": "-",
                            "after": (
                                len(
                                    granted_item_names
                                )
                            ),
                        },
                        "quantity": {
                            "label": "各アイテムの個数",
                            "before": "-",
                            "after": (
                                grant_item_quantity
                            ),
                        },
                    },
                )
            messages.success(
                request,
                f"{character.name}の情報を更新しました。",
            )

            return redirect("admin_panel")

        except ValueError as error:
            messages.error(
                request,
                str(error),
            )

    # GET / POST どちらでも装備一覧を使えるよう、
    # POST処理の外で取得する。
    equipments = (
        Equipment.objects
        .select_related(
            "item",
        )
        .order_by(
            "rank",
            "slot",
            "item__name",
        )
    )


    # ========================================
    # アイテム一覧
    # ========================================

    items = (
        Item.objects
        .exclude(
            category=Item.Category.EQUIPMENT,
        )
        .order_by(
            "category",
            "name",
        )
    )


    return render(
        request,
        "admin_player_edit.html",
        {
            "character": character,
            "equipments": equipments,
            "items": items,
        },
    )


@login_required

def admin_mode_logout(request):



    if request.method != "POST":

        return redirect("admin_panel")



    request.session["admin_mode"] = False



    messages.success(

        request,

        "管理者モードを解除しました。",

    )



    return redirect("home")



@login_required

def home(request):

    character = Character.objects.filter(

        user=request.user

    ).first()

    if character is None:
        return redirect("accounts:character_create")

        # ========================================
    # マイメニュー：実績・称号
    # ========================================

    from apps.achievements.models import (
        Achievement,
        CharacterAchievement,
    )

    from apps.achievements.services import (
        unlock_achievements,
        get_public_title,
    )

    # 現在の状態から獲得可能な実績を更新
    unlock_achievements(character)

    # 完全隠し実績は達成率に含めない
    achievement_total = (
        Achievement.objects
        .filter(
            is_active=True,
            is_secret=False,
        )
        .count()
    )

    achievement_count = (
        CharacterAchievement.objects
        .filter(
            character=character,
            achievement__is_active=True,
            achievement__is_secret=False,
        )
        .count()
    )

    achievement_completion = (
        round(
            achievement_count
            / achievement_total
            * 100,
            1,
        )
        if achievement_total
        else 0
    )

    equipped_title = get_public_title(
        character
    )

    from apps.raid.material_services import (
        expire_raid_materials,
        can_access_raid_exchange,
    )

    expire_raid_materials(character)

    raid_exchange_available = can_access_raid_exchange(
        character
    )

    from apps.raid.services import get_active_raid
    from apps.raid.models import RaidParticipant
    from apps.raid.phases import get_raid_phase

    home_raid = get_active_raid()
    home_raid_phase = None
    home_raid_participant = None

    if home_raid is not None:
        home_raid_phase = get_raid_phase(
            home_raid.current_hp,
            home_raid.max_hp,
        )

        home_raid_participant = RaidParticipant.objects.filter(
            session=home_raid,
            character=character,
        ).first()

    arena_context = {}
    battle_status = get_character_battle_status(character)

    max_unlocked_floor = 1



    main_attribute_name = "無"
    main_attribute_key = "neutral" 
    main_attribute_value = battle_status["max_attribute"]



    exploration_cooldown_remaining = 0

    exploration_cooldown_reduced = False

    active_boosts = []



    arena_max_floor = 100



    if character:



        # ========================================
        # 探索進行
        # ========================================

        max_unlocked_floor = (
            get_max_unlocked_floor(
                character
            )
        )


        arena_context = get_arena_home_context(
            character, max_hp=battle_status["max_hp"], max_mp=battle_status["max_mp"],
        )

        # ========================================
        # ホーム表示用メイン属性
        # 6属性の中で最も高い属性を表示
        # ========================================

        attribute_values = get_character_attribute_values(character)


        attribute_names = {
            "fire": "火",
            "water": "水",
            "grass": "草",
            "rock": "岩",
            "light": "光",
            "dark": "闇",
        }


        highest_attributes = [
            attribute
            for attribute, value
            in attribute_values.items()
            if value == main_attribute_value
        ]


        # 同率1位なら無属性扱い
        if len(highest_attributes) == 1:

            main_attribute_key = (
                highest_attributes[0]
            )

            main_attribute_name = (
                attribute_names[
                    main_attribute_key
                ]
            )

        else:

            main_attribute_key = "neutral"
            main_attribute_name = "無"

        # ========================================

        # 探索CT

        # ========================================



        exploration_cooldown_remaining = (

            character

            .get_exploration_cooldown_remaining()

        )



        exploration_cooldown_reduced = (

            character

            .is_exploration_cooldown_reduced()

        )

        # ========================================
        # 有効中ブースト
        # ========================================

        active_boosts = (
            get_active_boosts(
            character
            )
        )

            # ========================================
    # ホーム：個人チャット簡易一覧
    # ========================================

    home_chat_rows = []


    # ========================================
    # お気に入りプレイヤー
    # 最大3人
    # ========================================

    favorite_relations = (
        DirectChatFavorite.objects
        .filter(
            user=request.user,
        )
        .select_related(
            "favorite_user",
            "favorite_user__character",
        )
        .order_by(
            "created_at",
        )[:3]
    )


    added_user_ids = set()


    for favorite in favorite_relations:

        favorite_user = (
            favorite.favorite_user
        )


        if (
            favorite_user.pk
            == request.user.pk
        ):
            continue


        conversation = (
            DirectConversation.objects
            .filter(
                Q(
                    user1=request.user,
                    user2=favorite_user,
                )
                |
                Q(
                    user1=favorite_user,
                    user2=request.user,
                )
            )
            .first()
        )


        last_message = None

        unread_count = 0


        if conversation:

            last_message = (
                conversation.messages
                .order_by(
                    "-created_at",
                )
                .first()
            )


            unread_count = (
                conversation.messages
                .filter(
                    recipient=request.user,
                    is_read=False,
                )
                .count()
            )


        favorite_character = getattr(
            favorite_user,
            "character",
            None,
        )


        home_chat_rows.append(
            {
                "user":
                    favorite_user,

                "character":
                    favorite_character,

                "conversation":
                    conversation,

                "last_message":
                    last_message,

                "unread_count":
                    unread_count,

                "is_favorite":
                    True,
            }
        )


        added_user_ids.add(
            favorite_user.pk
        )


    # ========================================
    # 最近話したプレイヤー
    # お気に入りと重複させない
    # 合計最大5人
    # ========================================

    recent_conversations = (
        DirectConversation.objects
        .filter(
            Q(
                user1=request.user,
            )
            |
            Q(
                user2=request.user,
            )
        )
        .select_related(
            "user1",
            "user2",
            "user1__character",
            "user2__character",
        )
        .order_by(
            "-updated_at",
        )
    )


    for conversation in recent_conversations:

        if len(home_chat_rows) >= 5:
            break


        other_user = (
            conversation.get_other_user(
                request.user,
            )
        )


        if (
            other_user.pk
            in added_user_ids
        ):
            continue


        other_character = getattr(
            other_user,
            "character",
            None,
        )


        last_message = (
            conversation.messages
            .order_by(
                "-created_at",
            )
            .first()
        )


        unread_count = (
            conversation.messages
            .filter(
                recipient=request.user,
                is_read=False,
            )
            .count()
        )


        home_chat_rows.append(
            {
                "user":
                    other_user,

                "character":
                    other_character,

                "conversation":
                    conversation,

                "last_message":
                    last_message,

                "unread_count":
                    unread_count,

                "is_favorite":
                    False,
            }
        )


        added_user_ids.add(
            other_user.pk
        )


    # ========================================
    # ホーム全体の個人チャット未読件数
    # ========================================

    direct_chat_unread_total = (
        DirectMessage.objects
        .filter(
            recipient=request.user,
            is_read=False,
        )
        .count()
    )





    context = {

        "character": character,

        # 実績・称号
        "equipped_title": equipped_title,
        "achievement_total": achievement_total,
        "achievement_count": achievement_count,
        "achievement_completion": achievement_completion,

        "max_level": MAX_LEVEL,
        "max_overflow_exp": MAX_OVERFLOW_EXP,
        "reincarnation_exp_cost": REINCARNATION_EXP_CLAIM_COST,
        "reincarnation_exp_max_level": REINCARNATION_EXP_CLAIM_MAX_LEVEL,

        "main_attribute_name":
            main_attribute_name,

        "main_attribute_key":
            main_attribute_key,

        "main_attribute_value":
            main_attribute_value,
        "battle_status": battle_status,
        "battle_power": battle_status["battle_power"],

        "exploration_cooldown_remaining":

            exploration_cooldown_remaining,

        "exploration_cooldown_reduced":

            exploration_cooldown_reduced,

        "active_boosts":
            active_boosts,

        "arena_max_floor":

            arena_max_floor,

        "max_unlocked_floor":
            max_unlocked_floor,

        "max_exploration_floor":
            MAX_EXPLORATION_FLOOR,

        "exploration_floors":
            range(
                1,
                MAX_EXPLORATION_FLOOR + 1,
            ),

        "home_chat_rows":
            home_chat_rows,

        "direct_chat_unread_total":
            direct_chat_unread_total,

    }



    context.update(arena_context)

    # 未受取レイド報酬
    from apps.raid.models import RaidReward, RaidSession

    context["unclaimed_raid_reward_count"] = (
        RaidReward.objects.filter(
            participant__character=character,
            participant__session__status=RaidSession.Status.DEFEATED,
            participant__session__is_test=False,
            claimed_at__isnull=True,
        ).count()
    )

    # レイドバトル表示情報
    context.update({
        "raid_exchange_available": raid_exchange_available,
        "home_raid": home_raid,
        "home_raid_phase": home_raid_phase,
        "home_raid_participant": home_raid_participant,
    })

    return render(

        request,

        "home.html",

        context,

    )







def generate_reincarnation_bonus(character):

    total_points = next_reincarnation_points(character)



    stat_names = [

        "max_hp",

        "max_mp",

        "strength",

        "intelligence",

        "dexterity",

        "agility",

        "vitality",

        "luck",

        "fire",

        "water",

        "grass",

        "rock",

        "light",

        "dark",

    ]



    bonus_points = {stat: 0 for stat in stat_names}



    for _ in range(total_points):

        selected_stat = random.choice(stat_names)

        bonus_points[selected_stat] += 1



    return bonus_points



def calculate_reincarnation_stats(bonus_points):

    return {

        "max_hp": 30 + bonus_points["max_hp"] * 5,

        "max_mp": 10 + bonus_points["max_mp"] * 2,



        "strength": 5 + bonus_points["strength"],

        "intelligence": 5 + bonus_points["intelligence"],

        "dexterity": 5 + bonus_points["dexterity"],

        "agility": 5 + bonus_points["agility"],

        "vitality": 5 + bonus_points["vitality"],

        "luck": 5 + bonus_points["luck"],



        "fire": bonus_points["fire"],

        "water": bonus_points["water"],

        "grass": bonus_points["grass"],

        "rock": bonus_points["rock"],

        "light": bonus_points["light"],

        "dark": bonus_points["dark"],

    }



@login_required
@transaction.atomic
def again(request):

    character = Character.objects.select_for_update().filter(user=request.user).first()



    can_reincarnate = False

    total_points = 0

    bonus_points = None

    reincarnation_stats = None



    if character and character.level >= MAX_LEVEL:

        # プレビューはキャラクター・回帰世代に紐付ける。古いPOSTを次の回帰に使わない。
        preview_version = [
            "growth-v2", character.pk, character.reincarnation_count,
            character.legacy_reincarnation_points,
        ]
        if request.session.get("reincarnation_preview_version") != preview_version:
            request.session.pop("reincarnation_bonus_points", None)

        can_reincarnate = True

        total_points = next_reincarnation_points(character)



        # POST = 回帰確定

        if request.method == "POST":

            bonus_points = request.session.get("reincarnation_bonus_points")



            if bonus_points:

                reincarnation_stats = calculate_reincarnation_stats(

                    bonus_points

                )



                # 回帰後の基礎ステータスを保存

                character.max_hp = reincarnation_stats["max_hp"]

                character.current_hp = reincarnation_stats["max_hp"]



                character.max_mp = reincarnation_stats["max_mp"]

                character.current_mp = reincarnation_stats["max_mp"]



                character.strength = reincarnation_stats["strength"]

                character.intelligence = reincarnation_stats["intelligence"]

                character.dexterity = reincarnation_stats["dexterity"]

                character.agility = reincarnation_stats["agility"]

                character.vitality = reincarnation_stats["vitality"]

                character.luck = reincarnation_stats["luck"]



                character.fire = reincarnation_stats["fire"]

                character.water = reincarnation_stats["water"]

                character.grass = reincarnation_stats["grass"]

                character.rock = reincarnation_stats["rock"]

                character.light = reincarnation_stats["light"]

                character.dark = reincarnation_stats["dark"]



                # 回帰処理

                from apps.battle.skill_access import inherit_skill
                inherited = inherit_skill(character, character.job)
                character.job = "wanderer"

                character.level = 1

                character.pending_reincarnation_exp = min(character.exp, MAX_OVERFLOW_EXP)
                character.reincarnation_exp_generation = (
                    uuid4() if character.pending_reincarnation_exp else None
                )
                character.exp = 0

                character.reincarnation_count += 1

                # 通常キャラクターの回帰後ステータスを保存
                character.save()

                # 闘技場専用HP・MPも回帰後の最大値まで回復
                arena_state = get_arena_state(character)

                arena_state.current_hp = character.max_hp
                arena_state.current_mp = character.max_mp

                arena_state.save(
                    update_fields=[
                        "current_hp",
                        "current_mp",
                        "updated_at",
                    ]
                )


                # 使用済み抽選結果を削除

                request.session.pop(

                    "reincarnation_bonus_points",

                    None,

                )



                # 回帰成功メッセージを表示

                messages.success(

                    request,

                    f"回帰が完了しました！回帰回数：{character.reincarnation_count}回",

                )

                if inherited is not None:
                    messages.success(request, f"「{inherited.name}」を永久習得しました！")
                else:
                    messages.info(request, "回帰前の職業のスキルはすべて永久習得済みです。")
                from apps.achievements.services import unlock_and_notify

                unlock_and_notify(request, character)

                request.session.pop("reincarnation_preview_version", None)



                return redirect("home")



        # GET = 回帰結果のプレビュー

        bonus_points = request.session.get(

            "reincarnation_bonus_points"

        )



        # まだ抽選していない場合だけ新しく生成

        if bonus_points is None:

            bonus_points = generate_reincarnation_bonus(character)



            request.session["reincarnation_bonus_points"] = (

                bonus_points

            )
            request.session["reincarnation_preview_version"] = preview_version



        reincarnation_stats = calculate_reincarnation_stats(

            bonus_points

        )



    else:

        # Lv100未満なら古い抽選結果を消す

        request.session.pop(

            "reincarnation_bonus_points",

            None,

        )



    context = {

        "character": character,

        "can_reincarnate": can_reincarnate,
        "max_overflow_exp": MAX_OVERFLOW_EXP,
        "reincarnation_exp_cost": REINCARNATION_EXP_CLAIM_COST,
        "reincarnation_exp_max_level": REINCARNATION_EXP_CLAIM_MAX_LEVEL,

        "total_points": total_points,

        "bonus_points": bonus_points,

        "reincarnation_stats": reincarnation_stats,

    }



    return render(request, "again.html", context)


@login_required
@require_POST
@csrf_protect
@transaction.atomic
def claim_reincarnation_exp(request):
    from apps.achievements.services import unlock_and_notify

    character = Character.objects.select_for_update().filter(user=request.user).first()
    if character is None:
        return redirect("accounts:character_create")

    if not 1 <= character.level <= REINCARNATION_EXP_CLAIM_MAX_LEVEL:
        messages.error(request, f"持ち越し経験値はLv.{REINCARNATION_EXP_CLAIM_MAX_LEVEL}まで受け取れます。")
    elif not character.pending_reincarnation_exp:
        messages.error(request, "受け取れる持ち越し経験値がありません。")
    elif (
        character.reincarnation_exp_generation is None
        or request.POST.get("generation") != str(character.reincarnation_exp_generation)
    ):
        messages.error(request, "受け取り画面が古くなりました。現在の内容を確認してください。")
    elif character.gold < REINCARNATION_EXP_CLAIM_COST:
        messages.error(request, f"持ち越し経験値の受け取りには{REINCARNATION_EXP_CLAIM_COST}Qが必要です。所持Qが不足しています。")
    else:
        gained_exp = character.pending_reincarnation_exp
        character.gold -= REINCARNATION_EXP_CLAIM_COST
        clear_pending_reincarnation_exp(character)
        apply_character_exp(character, gained_exp)
        unlock_and_notify(request, character)
        messages.success(request, f"{gained_exp:,} EXPを受け取りました。")

    return redirect("again")


# ========================================
# サーバー告知管理
# ========================================

from apps.game.models import ServerAnnouncement
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from django.views.decorators.cache import never_cache


@login_required
@require_POST
def admin_server_announcement(request):

    if not is_admin_mode_active(request):
        messages.error(
            request,
            "管理者権限がありません。",
        )
        return redirect("home")

    message = request.POST.get(
        "message", ""
    ).strip()

    is_active = (
        request.POST.get("is_active") == "on"
    )

    if len(message) > 300:
        messages.error(
            request,
            "告知は300文字以内で入力してください。",
        )
        return redirect("admin_panel")

    if is_active and not message:
        messages.error(
            request,
            "告知内容を入力してください。",
        )
        return redirect("admin_panel")

    ServerAnnouncement.objects.update_or_create(
        pk=1,
        defaults={
            "message": message,
            "is_active": is_active,
            "updated_by": request.user,
        },
    )

    messages.success(
        request,
        "サーバー告知を更新しました。",
    )

    return redirect("admin_panel")


# ========================================
# サーバー告知取得API
# ========================================

@never_cache
@login_required
@require_GET
def server_announcement_api(request):

    announcement = (
        ServerAnnouncement.objects
        .filter(pk=1, is_active=True)
        .first()
    )

    return JsonResponse({
        "is_active": bool(announcement),
        "message": (
            announcement.message
            if announcement else ""
        ),
    })
