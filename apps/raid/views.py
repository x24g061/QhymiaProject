from uuid import UUID, uuid4

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from .services import (
    RaidError,
    summon_raid_boss,
    cancel_raid_boss,
    heal_raid_boss,
    update_raid_boss_stats,
    update_raid_master_stats,
    RAID_EDITABLE_STATS,
)


@login_required
@require_POST
def admin_raid_action(request):

    from config.views import is_admin_mode_active

    if not is_admin_mode_active(request):
        messages.error(
            request,
            "管理者権限がありません。",
        )
        return redirect("home")

    action = request.POST.get("action")

    try:

        if action == "summon":

            mode = request.POST.get(
                "summon_mode", ""
            )

            if mode not in ("official", "test"):

                raise RaidError(
                    "召喚モードを選択してください。"
                )

            is_test = mode == "test"

            max_hp = None

            if is_test:

                raw_hp = request.POST.get(
                    "max_hp", ""
                ).strip()

                if raw_hp:

                    try:
                        max_hp = int(raw_hp)

                    except ValueError:

                        raise RaidError(
                            "最大HPは整数で入力してください。"
                        )

            session = summon_raid_boss(
                request.user,
                max_hp=max_hp,
                is_test=is_test,
            )

            mode_name = (
                "テスト召喚"
                if is_test else "正式召喚"
            )

            messages.success(
                request,
                f"{session.boss.name}を{mode_name}しました！",
            )

        elif action == "update_auto_hp":

            from .services import update_raid_auto_hp_settings

            enabled = request.POST.get("auto_hp_enabled", "0")

            if enabled not in ("0", "1"):
                raise RaidError("自動HP設定が不正です。")

            try:
                per_player = int(request.POST.get("hp_per_active_player", ""))
                minimum = int(request.POST.get("auto_hp_min", ""))
                maximum = int(request.POST.get("auto_hp_max", ""))
            except ValueError:
                raise RaidError("HP設定は整数で入力してください。")

            boss = update_raid_auto_hp_settings(
                enabled=enabled == "1",
                per_player=per_player,
                minimum=minimum,
                maximum=maximum,
            )

            messages.success(
                request,
                f"{boss.name}の自動HP設定を保存しました。",
            )

        elif action == "update_master_stats":

            stats = {}

            for field in RAID_EDITABLE_STATS:

                try:
                    stats[field] = int(
                        request.POST.get(field, "")
                    )

                except ValueError:
                    raise RaidError(
                        f"{field}は整数で入力してください。"
                    )

            boss = update_raid_master_stats(stats)

            messages.success(
                request,
                f"{boss.name}の次回召喚用能力値を変更しました。",
            )

        elif action in ("cancel", "heal", "update_stats"):

            try:
                session_id = int(
                    request.POST.get("session_id", "")
                )
            except ValueError:
                raise RaidError(
                    "対象のレイドイベントが不正です。"
                )

            if not 1 <= session_id <= 2**63 - 1:
                raise RaidError(
                    "対象のレイドイベントが不正です。"
                )

            if action == "cancel":

                session = cancel_raid_boss(session_id)

                if session.status == RaidSession.Status.EXPIRED:
                    messages.warning(
                        request,
                        f"{session.boss.name}は制限時間超過により討伐失敗となりました。",
                    )
                else:
                    messages.success(
                        request,
                        f"{session.boss.name}を強制消滅させました。",
                    )

            elif action == "update_stats":

                stats = {}

                for field in RAID_EDITABLE_STATS:

                    try:
                        stats[field] = int(
                            request.POST.get(field, "")
                        )

                    except ValueError:
                        raise RaidError(
                            f"{field}は整数で入力してください。"
                        )

                session = update_raid_boss_stats(
                    session_id,
                    stats,
                )

                messages.success(
                    request,
                    f"{session.boss.name}の能力値を変更しました。",
                )

            else:

                session = heal_raid_boss(session_id)

                messages.success(
                    request,
                    f"{session.boss.name}のHPを全回復しました。",
                )

        else:

            raise RaidError(
                "無効なレイド管理操作です。"
            )

    except RaidError as exc:

        messages.error(request, str(exc))

    return redirect("admin_panel")


# ========================================
# プレイヤー向けレイド画面
# ========================================

from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.accounts.models import Character

from .models import (
    RaidSession,
    RaidParticipant,
    RaidBattleHistory,
)

from .services import get_active_raid

from .buffs import get_raid_buff_choices

from .phases import get_raid_phase

from .part_effects import is_core_unlocked

from .battle_services import (
    challenge_raid_boss,
    get_raid_cooldown_remaining,
)



def is_raid_debug_mode(request):

    from apps.accounts.debug_mode import is_debug_mode
    from config.views import is_admin_authorized

    return (
        is_debug_mode(request)
        and is_admin_authorized(request.user)
    )


@login_required
@require_GET
def raid_home(request):

    character = Character.objects.filter(
        user=request.user
    ).first()

    if character is None:
        return redirect("home")

    raid = get_active_raid()

    participant = None
    phase = None
    parts = []
    rankings = []
    histories = []
    core_unlocked = False

    if raid is not None:

        participant = RaidParticipant.objects.filter(
            session=raid,
            character=character,
        ).first()

        phase = get_raid_phase(
            raid.current_hp,
            raid.max_hp,
        )

        parts = raid.parts.select_related("part")

        core_unlocked = is_core_unlocked(raid)

        rankings = raid.participants.select_related(
            "character"
        )[:20]

        if participant is not None:

            histories = participant.battle_histories.all()[:20]

    return render(
        request,
        "raid/home.html",
        {
            "character": character,
            "raid": raid,
            "participant": participant,
            "phase": phase,
            "parts": parts,
            "rankings": rankings,
            "histories": histories,
            "core_unlocked": core_unlocked,
            "buffs": get_raid_buff_choices(character.job),
            "request_id": str(uuid4()),
            "cooldown_remaining":
                get_raid_cooldown_remaining(
                    participant,
                    debug_mode=is_raid_debug_mode(request),
                ),
        },
    )


# ========================================
# レイド挑戦処理
# ========================================

@login_required
@require_POST
def raid_challenge(request):

    character = Character.objects.filter(
        user=request.user
    ).first()

    if character is None:
        return redirect("home")

    try:

        session_id = int(
            request.POST.get("session_id", "")
        )

        if not 1 <= session_id <= 2**63 - 1:
            raise ValueError

    except (ValueError, TypeError):

        messages.error(
            request,
            "レイドイベントの指定が不正です。",
        )

        return redirect("raid:home")

    try:

        request_id = UUID(
            request.POST.get("request_id", "")
        )

    except (ValueError, TypeError, AttributeError):

        messages.error(
            request,
            "戦闘リクエストが不正です。画面を開き直してください。",
        )

        return redirect("raid:home")

    buff_codes = request.POST.getlist("buffs")

    target_code = request.POST.get(
        "target_code", "body"
    )

    try:

        result = challenge_raid_boss(
            character=character,
            session_id=session_id,
            buff_codes=buff_codes,
            target_code=target_code,
            request_id=request_id,
            debug_mode=is_raid_debug_mode(request),
        )

    except RaidError as exc:

        messages.error(request, str(exc))

        return redirect("raid:home")

    return redirect(
        "raid:battle_result",
        history_id=result["history_id"],
    )


# ========================================
# 保存済み戦闘結果の表示
# ========================================

@login_required
@require_GET
def raid_battle_result(request, history_id):

    from django.shortcuts import get_object_or_404
    from django.http import Http404

    character = Character.objects.filter(
        user=request.user,
    ).first()

    if character is None:
        return redirect("home")

    if not 1 <= history_id <= 2**63 - 1:
        raise Http404

    history = get_object_or_404(
        RaidBattleHistory,
        pk=history_id,
        participant__character=character,
    )

    if not history.result_data:

        messages.error(
            request,
            "この戦闘の詳細結果は保存されていません。",
        )

        return redirect("raid:home")

    return render(
        request,
        "raid/result.html",
        {
            "character": character,
            "result": history.result_data,
        },
    )


# ========================================
# レイド報酬一覧
# ========================================

@login_required
@require_GET
def raid_rewards(request):

    from .models import RaidReward
    from .rewards import RAID_TITLE_DEFINITIONS
    from .reward_services import RAID_REWARD_ITEMS

    character = Character.objects.filter(
        user=request.user,
    ).first()

    if character is None:
        return redirect("home")

    rewards = (
        RaidReward.objects
        .filter(
            participant__character=character,
            participant__session__status=RaidSession.Status.DEFEATED,
            participant__session__is_test=False,
        )
        .select_related(
            "participant",
            "participant__session",
            "participant__session__boss",
        )
        .order_by(
            "-participant__session__ended_at",
            "-pk",
        )
    )

    reward_rows = []

    for reward in rewards:

        items = []

        for field, name in RAID_REWARD_ITEMS.items():

            quantity = getattr(reward, field)

            if quantity > 0:

                items.append({
                    "name": name,
                    "quantity": quantity,
                })

        titles = [
            RAID_TITLE_DEFINITIONS[code]
            for code in reward.title_codes
            if code in RAID_TITLE_DEFINITIONS
        ]

        reward_rows.append({
            "reward": reward,
            "items": items,
            "titles": titles,
        })

    return render(
        request,
        "raid/rewards.html",
        {
            "character": character,
            "reward_rows": reward_rows,
            "unclaimed_count": rewards.filter(
                claimed_at__isnull=True,
            ).count(),
        },
    )


# ========================================
# レイド報酬受取
# ========================================

@login_required
@require_POST
def raid_claim_reward(request):

    from .reward_services import claim_raid_reward

    character = Character.objects.filter(
        user=request.user,
    ).first()

    if character is None:
        return redirect("home")

    try:

        reward_id = int(
            request.POST.get("reward_id", "")
        )

        if not 1 <= reward_id <= 2**63 - 1:
            raise ValueError

    except (ValueError, TypeError):

        messages.error(
            request,
            "報酬の指定が不正です。",
        )

        return redirect("raid:rewards")

    try:

        claim_raid_reward(
            character=character,
            reward_id=reward_id,
        )

        messages.success(
            request,
            "レイド報酬を受け取りました！",
        )

    except RaidError as exc:

        messages.error(
            request,
            str(exc),
        )

    return redirect("raid:rewards")


# ========================================
# レイド討伐履歴一覧
# ========================================

@login_required
@require_GET
def raid_history(request):

    from django.core.paginator import Paginator
    from django.db.models import Count, Q

    character = Character.objects.filter(
        user=request.user,
    ).first()

    if character is None:
        return redirect("home")

    raids = (
        RaidSession.objects
        .filter(
            status=RaidSession.Status.DEFEATED,
            current_hp=0,
        )
        .select_related("boss")
        .annotate(
            contributor_count=Count(
                "participants",
                filter=Q(
                    participants__total_damage__gt=0,
                ),
                distinct=True,
            ),
            broken_parts=Count(
                "parts",
                filter=Q(parts__current_hp=0),
                distinct=True,
            ),
        )
        .order_by("-ended_at", "-pk")
    )

    page = Paginator(raids, 10).get_page(
        request.GET.get("page")
    )

    return render(
        request,
        "raid/history.html",
        {
            "character": character,
            "page": page,
        },
    )


# ========================================
# レイド討伐詳細・最終ランキング
# ========================================

@login_required
@require_GET
def raid_history_detail(request, session_id):

    from django.shortcuts import get_object_or_404
    from django.core.paginator import Paginator
    from .models import RaidReward

    character = Character.objects.filter(
        user=request.user,
    ).first()

    if character is None:
        return redirect("home")

    if not 1 <= session_id <= 2**63 - 1:

        from django.http import Http404

        raise Http404

    raid = get_object_or_404(
        RaidSession.objects.select_related("boss"),
        pk=session_id,
        status=RaidSession.Status.DEFEATED,
        current_hp=0,
    )

    rankings = (
        RaidReward.objects
        .filter(participant__session=raid)
        .select_related(
            "participant",
            "participant__character",
        )
        .order_by("ranking", "pk")
    )

    my_reward = rankings.filter(
        participant__character=character,
    ).first()

    last_attack = rankings.filter(
        is_last_attack=True,
    ).first()

    parts = list(
        raid.parts.select_related("part")
    )

    page = Paginator(rankings, 50).get_page(
        request.GET.get("page")
    )

    return render(
        request,
        "raid/history_detail.html",
        {
            "character": character,
            "raid": raid,
            "page": page,
            "parts": parts,
            "participant_count": page.paginator.count,
            "broken_part_count": sum(
                part.is_broken for part in parts
            ),
            "my_reward": my_reward,
            "last_attack": last_attack,
        },
    )


# ========================================
# レイド素材交換所
# ========================================

@login_required
@require_GET
def raid_exchange(request):

    from apps.inventory.models import Item, InventoryItem

    from .exchange import (
        SHARD,
        FRAGMENT,
        CORE,
        RAID_EXCHANGE_RECIPES,
    )

    character = Character.objects.filter(
        user=request.user,
    ).first()

    if character is None:
        return redirect("home")

    from django.http import Http404
    from .material_services import (
        expire_raid_materials,
        can_access_raid_exchange,
        get_valid_material_quantities,
    )

    expire_raid_materials(character)

    if not can_access_raid_exchange(character):
        raise Http404()

    materials = get_valid_material_quantities(character)

    available_items = set(
        Item.objects.exclude(
            category=Item.Category.EQUIPMENT,
        ).values_list(
            "name",
            flat=True,
        )
    )

    rows = []

    for recipe in RAID_EXCHANGE_RECIPES:

        costs = [
            {
                "name": name,
                "required": quantity,
                "owned": materials.get(name, 0),
                "enough": (
                    materials.get(name, 0)
                    >= quantity
                ),
            }
            for name, quantity
            in recipe.costs.items()
        ]

        available = (
            recipe.item_name in available_items
        )

        rows.append({

            "recipe": recipe,

            "costs": costs,

            "request_id": str(uuid4()),

            "available": available,

            "can_exchange": (
                available
                and all(
                    cost["enough"]
                    for cost in costs
                )
            ),

        })

    from .models import RaidExchangeHistory

    histories = (
        RaidExchangeHistory.objects
        .filter(character=character)[:10]
    )

    return render(
        request,
        "raid/exchange.html",
        {
            "character": character,
            "materials": materials,
            "rows": rows,
            "histories": histories,
        },
    )


# ========================================
# レイド素材交換実行
# ========================================

@login_required
@require_POST
def raid_exchange_execute(request):

    from .exchange_services import (
        exchange_raid_materials,
    )

    character = Character.objects.filter(
        user=request.user,
    ).first()

    if character is None:
        return redirect("home")

    from django.http import Http404
    from .material_services import (
        expire_raid_materials,
        can_access_raid_exchange,
    )

    expire_raid_materials(character)

    if not can_access_raid_exchange(character):
        raise Http404()

    try:

        result = exchange_raid_materials(
            character=character,
            recipe_code=request.POST.get(
                "recipe_code", ""
            ),
            request_id=request.POST.get(
                "request_id", ""
            ),
        )

        messages.success(
            request,
            f"{result.item_name}を"
            f"{result.quantity}個交換しました！",
        )

    except RaidError as exc:

        messages.error(
            request,
            str(exc),
        )

    return redirect("raid:exchange")


# ========================================
# 深淵の宝箱開封画面
# ========================================

@login_required
@require_GET
def raid_treasure(request):

    from apps.inventory.models import InventoryItem
    from .models import RaidTreasureHistory
    from .exchange import TREASURE
    from .treasure import TREASURE_DROPS

    character = Character.objects.filter(
        user=request.user,
    ).first()

    if character is None:
        return redirect("home")

    inventory = InventoryItem.objects.filter(
        character=character,
        item__name=TREASURE,
        item__is_usable=True,
    ).first()

    drops = [
        {
            "name": (
                "ランダムな属性の種"
                if drop.item_name == "random_seed"
                else drop.item_name
            ),
            "quantity": drop.quantity,
            "weight": drop.weight,
        }
        for drop in TREASURE_DROPS
    ]

    histories = RaidTreasureHistory.objects.filter(
        character=character,
    )[:10]

    return render(
        request,
        "raid/treasure.html",
        {
            "character": character,
            "quantity": (
                inventory.quantity
                if inventory else 0
            ),
            "request_id": str(uuid4()),
            "drops": drops,
            "histories": histories,
        },
    )


# ========================================
# 深淵の宝箱開封処理
# ========================================

@login_required
@require_POST
def raid_treasure_open(request):

    from .treasure_services import open_raid_treasure

    character = Character.objects.filter(
        user=request.user,
    ).first()

    if character is None:
        return redirect("home")

    try:

        result = open_raid_treasure(
            character=character,
            request_id=request.POST.get(
                "request_id", ""
            ),
        )

        if result.item_name.endswith("（期限切れ・消滅）"):
            messages.warning(
                request,
                "素材が抽選されましたが、有効期限切れのため消滅しました。",
            )
        else:
            messages.success(
                request,
                f"深淵の宝箱から"
                f"{result.item_name}を"
                f"{result.quantity}個獲得しました！",
            )

    except RaidError as exc:

        messages.error(
            request,
            str(exc),
        )

    return redirect("raid:treasure")
