import random
from datetime import timedelta

from django.utils import timezone
from django.db import transaction
from django.db.models import Prefetch

from apps.battle.arena_engine import ArenaBattleEngine
from apps.battle.engine.character_stats import get_character_battle_max_resource
from apps.battle.models import (
    ArenaBattleHistory,
    ArenaFloor,
    ArenaState,
)
from apps.battle.drops import grant_arena_drop
from apps.inventory.models import OwnedEquipment

from apps.accounts.models import Character
from apps.accounts.growth import apply_character_exp
from apps.accounts.beginner_buff import (
    is_beginner_buff_active,
    BEGINNER_EXP_MULTIPLIER,
)


def get_arena_state(character):
    """初期化漏れのキャラクターを補完し、既存のHP/MPは維持する。"""
    state, _ = ArenaState.objects.get_or_create(
        character=character,
        defaults={
            "floor_id": 1,
            "current_hp": character.max_hp,
            "current_mp": character.max_mp,
        },
    )
    return state


def get_arena_home_context(character, *, max_hp, max_mp):
    """
    ホーム画面の闘技場情報。

    ・フロアマスターが存在する階だけ表示
    ・1階 → 100階の順番
    ・現在階は強調表示
    ・挑戦処理用の現在階マスター情報も返す
    """

    state = get_arena_state(
        character
    )


    # ========================================
    # 現在階
    # ========================================

    current_floor = (
        ArenaFloor.objects
        .select_related(
            "master",
            "master__arena_state",
        )
        .get(
            pk=state.floor_id
        )
    )


    # ========================================
    # マスターがいる階だけ取得
    # ========================================

    occupied_floors = (
        ArenaFloor.objects
        .filter(
            master__isnull=False
        )
        .select_related(
            "master",
            "master__arena_state",
        )
        .prefetch_related(Prefetch(
            "master__owned_equipments",
            queryset=OwnedEquipment.objects.filter(is_equipped=True)
            .exclude(character=character)
            .only("character_id", "special_effect"),
            to_attr="arena_display_equipment",
        ))
        .order_by(
            "floor"
        )
    )


    # ========================================
    # ホーム表示用カード
    # ========================================

    cards = []

    for floor in occupied_floors:

        master = floor.master

        master_state = getattr(
            master,
            "arena_state",
            None,
        )


        if master.pk == character.pk:
            master_max_hp, master_max_mp = max_hp, max_mp
        else:
            master_max_hp = get_character_battle_max_resource(
                master, "hp", equipped_items=master.arena_display_equipment,
            )
            master_max_mp = get_character_battle_max_resource(
                master, "mp", equipped_items=master.arena_display_equipment,
            )

        cards.append(
            {
                "floor":
                    floor.floor,

                "is_current":
                    floor.floor
                    == state.floor_id,

                "master":
                    master,

                "is_self":
                    master.pk
                    == character.pk,

                "hp": (
                    min(master_state.current_hp, master_max_hp)
                    if master_state
                    else 0
                ),

                "mp": (
                    min(master_state.current_mp, master_max_mp)
                    if master_state
                    else 0
                ),

                "max_hp": master_max_hp,
                "max_mp": master_max_mp,

                "attribute":
                    master.get_main_attribute(),
            }
        )


    return {
        "arena_state":
            state,

        "arena_cards":
            cards,

        "arena_hp": min(state.current_hp, max_hp),
        "arena_mp": min(state.current_mp, max_mp),

        # 現在階の挑戦処理用
        "arena_master":
            current_floor.master,

        "arena_is_master":
            current_floor.master_id
            == character.pk,
    }
# ========================================================
# 闘技場・探索共通クールタイム
# ========================================================

def _lock_and_check_arena_cooldown(character):
    """
    最新のキャラクター情報をロックして、
    探索・闘技場共通CTを確認する。
    """
    locked_character = (
        Character.objects
        .select_for_update()
        .get(pk=character.pk)
    )

    now = timezone.now()

    cooldown_until = (
        locked_character.exploration_cooldown_until
    )

    if cooldown_until and cooldown_until > now:
        raise ValueError(
            "クールタイム中です。"
            "時間をおいて再挑戦してください。"
        )

    return locked_character


def _start_arena_cooldown(character):
    """
    探索と共通のCTを開始する。
    通常40秒、短縮中20秒。
    """
    seconds = (
        character.get_exploration_cooldown_seconds()
    )

    character.exploration_cooldown_until = (
        timezone.now() + timedelta(seconds=seconds)
    )

    character.save(
        update_fields=[
            "exploration_cooldown_until",
            "updated_at",
        ]
    )


@transaction.atomic
def claim_vacant_arena_floor(character):
    """
    現在階の空席を獲得する。

    戦闘は行わず、HP/MPを全回復する。

    戻り値:
        claimed        空席獲得
        occupied       他プレイヤーがマスター
        already_master 自分がマスター
    """

    # 現在階を確認
    state = ArenaState.objects.get(
        character=character,
    )

    # 同時獲得を防ぐため階層をロック
    floor = (
        ArenaFloor.objects
        .select_for_update()
        .get(floor=state.floor_id)
    )

    # 最新の状態をロックして取得
    state = (
        ArenaState.objects
        .select_for_update()
        .get(pk=state.pk)
    )

    # ロック待ちの間に移動していた場合
    if state.floor_id != floor.floor:
        raise ValueError(
            "闘技場の階層が変更されました。再試行してください。"
        )

    # 既にマスターがいる場合
    if floor.master_id is not None:

        if floor.master_id == character.pk:
            return "already_master"

        return "occupied"

    # 他の階のマスターとの重複を防ぐ
    if ArenaFloor.objects.filter(
        master=character,
    ).exists():
        raise ValueError(
            "既に別の階のマスターです。"
        )

    # CTをチェックし、最新のキャラクターを取得
    locked_character = (
        _lock_and_check_arena_cooldown(character)
    )

    # 空席を獲得
    floor.master = character
    floor.save(
        update_fields=["master"]
    )

    # Arena専用HP/MPを全回復
    state.current_hp = locked_character.max_hp
    state.current_mp = locked_character.max_mp

    state.save(
        update_fields=[
            "current_hp",
            "current_mp",
        ]
    )

    # 空席獲得でも共通CTを開始
    _start_arena_cooldown(locked_character)

    return "claimed"


# ========================================================
# 闘技場PvP：マスターとの対戦・階層移動
# ========================================================

@transaction.atomic
def challenge_arena_master(challenger):
    """
    現在階のフロアマスターに挑戦する。

    勝利：
        挑戦者が新マスターになる。
        旧マスターは1階上へ移動する。
        両者の闘技場HP/MPを全回復する。

    敗北：
        挑戦者は2階下降する（最低1階）。

    引き分け：
        挑戦者は1階下降する（最低1階）。

    敗北・引き分け時：
        挑戦者の闘技場HP/MPを全回復する。
        防衛者は移動せず、戦闘後のHP/MPを引き継ぐ。
    """

    # 現在階を一旦取得
    initial_state = ArenaState.objects.get(
        character=challenger,
    )

    # 対象フロアをロック
    floor = (
        ArenaFloor.objects
        .select_for_update()
        .get(pk=initial_state.floor_id)
    )

    if floor.master_id is None:
        raise ValueError(
            "現在階は空席です。"
        )

    if floor.master_id == challenger.pk:
        raise ValueError(
            "自分自身には挑戦できません。"
        )

    defender = floor.master

    # 両者のArenaStateを一定の順番でロック
    states = {
        state.character_id: state
        for state in (
            ArenaState.objects
            .select_for_update()
            .filter(
                character_id__in=[
                    challenger.pk,
                    defender.pk,
                ],
            )
            .order_by("character_id")
        )
    }

    if (
        challenger.pk not in states
        or defender.pk not in states
    ):
        raise ValueError(
            "闘技場の状態が見つかりません。"
        )

    challenger_state = states[challenger.pk]
    defender_state = states[defender.pk]

    # ロック待ちの間に状態が変わっていないか確認
    if challenger_state.floor_id != floor.floor:
        raise ValueError(
            "挑戦者の階層が変更されました。"
        )

    if defender_state.floor_id != floor.floor:
        raise ValueError(
            "マスターの階層が一致しません。"
        )

    # 他の階のマスターからの挑戦は現段階では禁止
    if ArenaFloor.objects.filter(
        master_id=challenger.pk,
    ).exists():
        raise ValueError(
            "既に別の階のマスターです。"
        )

    # CTをチェックし、挑戦者の最新情報を取得
    locked_challenger = (
        _lock_and_check_arena_cooldown(challenger)
    )


    # ========================================
    # PvP自動戦闘
    # ========================================

    engine = ArenaBattleEngine(
        locked_challenger,
        defender,
        challenger_state,
        defender_state,
    )

    result = engine.run()
    winner = result["winner"]

    if winner not in {
        "challenger",
        "defender",
        "draw",
    }:
        raise ValueError(
            "不正な戦闘結果です。"
        )


    # ========================================
    # EXP報酬
    # ========================================

    if winner == "challenger":
        gained_exp = random.randint(8, 13)
    else:
        gained_exp = 8

    # ビギナーバフ：獲得経験値2倍
    if is_beginner_buff_active(locked_challenger.user):
        gained_exp *= BEGINNER_EXP_MULTIPLIER

    # レベルアップ時も通常HP/MPは回復しない
    apply_character_exp(
        locked_challenger,
        gained_exp,
    )


    # ========================================
    # 闘技場ドロップ
    # ========================================

    drop_result = None

    if winner == "challenger":
        drop_result = grant_arena_drop(
            character=locked_challenger,
            win_streak=locked_challenger.arena_win_streak,
        )


    # ========================================
    # 戦闘直後のHP/MPを保持
    # ========================================

    battle_hp_mp = {
        "challenger_hp": result["challenger_hp"],
        "challenger_mp": result["challenger_mp"],
        "defender_hp": result["defender_hp"],
        "defender_mp": result["defender_mp"],
    }

    # ========================================
    # 挑戦者勝利
    # ========================================

    if winner == "challenger":

        floor.master = challenger
        floor.save(
            update_fields=["master"]
        )

        # 挑戦者は現在階のマスター
        challenger_state.current_hp = locked_challenger.max_hp
        challenger_state.current_mp = locked_challenger.max_mp

        # 旧マスターは1階層上へ
        defender_state.floor_id = min(
            100,
            floor.floor + 1,
        )

        defender_state.current_hp = defender.max_hp
        defender_state.current_mp = defender.max_mp

        history_result = ArenaBattleHistory.Result.WIN

    # ========================================
    # 挑戦者敗北・引き分け
    # ========================================


    else:

        if winner == "defender":
            # 敗北：挑戦者は2階下降
            challenger_state.floor_id = max(
                1,
                floor.floor - 2,
            )

        else:
            # 引き分け：挑戦者は1階下降
            challenger_state.floor_id = max(
                1,
                floor.floor - 1,
            )


        challenger_state.current_hp = locked_challenger.max_hp
        challenger_state.current_mp = locked_challenger.max_mp 

        # 防衛者は階層を維持し、HP/MPを引き継ぐ
        defender_state.current_hp = max(
            0,
            result["defender_hp"],
        )

        defender_state.current_mp = max(
            0,
            result["defender_mp"],
        )

        if winner == "defender":
            history_result = ArenaBattleHistory.Result.LOSS
        else:
            history_result = ArenaBattleHistory.Result.DRAW


    # ========================================
    # 連勝数・直近対戦結果
    # ========================================

    if winner == "challenger":
        locked_challenger.arena_win_streak += 1
        locked_challenger.arena_last_result = "win"

    elif winner == "defender":
        locked_challenger.arena_win_streak = 0
        locked_challenger.arena_last_result = "loss"

    else:
        locked_challenger.arena_win_streak = 0
        locked_challenger.arena_last_result = "draw"

    locked_challenger.save(
        update_fields=[
            "arena_win_streak",
            "arena_last_result",
            "updated_at",
        ]
    )


    # ========================================
    # ArenaStateを保存
    # ========================================

    challenger_state.save(
        update_fields=[
            "floor",
            "current_hp",
            "current_mp",
            "updated_at",
        ]
    )

    defender_state.save(
        update_fields=[
            "floor",
            "current_hp",
            "current_mp",
            "updated_at",
        ]
    )

    # ========================================
    # 対戦履歴
    # ========================================

    history = ArenaBattleHistory.objects.create(
        challenger=challenger,
        defender=defender,
        floor=floor.floor,
        result=history_result,
        battle_logs=result["logs"],
        battle_timeline=result.get("timeline", []),
        gained_exp=gained_exp,
        drop_result=drop_result,
        challenger_hp_after=battle_hp_mp["challenger_hp"],
        challenger_mp_after=battle_hp_mp["challenger_mp"],
        defender_hp_after=battle_hp_mp["defender_hp"],
        defender_mp_after=battle_hp_mp["defender_mp"],
        challenger_floor_after=challenger_state.floor_id,
        defender_floor_after=defender_state.floor_id,
    )

    # 探索・闘技場共通CT開始
    _start_arena_cooldown(locked_challenger)

    # ========================================
    # 闘技場実績の達成判定
    # ========================================

    from apps.achievements.services import unlock_achievements

    # 挑戦者は既存のキャラクターロック内で判定
    newly_unlocked = unlock_achievements(locked_challenger)

    # 防衛者は戦闘の確定後に実績判定・通知
    from apps.achievements.notifications import (
        unlock_with_pending_notification,
    )

    transaction.on_commit(
        lambda: unlock_with_pending_notification(defender),
        robust=True,
    )

    return {
        "newly_unlocked_achievements": [
            {
                "name": achievement.title_name,
                "rank": achievement.rank,
            }
            for achievement in newly_unlocked
        ],
        "winner": winner,
        "history_id": history.pk,
        "gained_exp": gained_exp,
        "challenger_floor": challenger_state.floor_id,
        "defender_floor": defender_state.floor_id,
        "drop_result": drop_result,
    }
