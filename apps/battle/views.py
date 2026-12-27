from apps.anti_bot.outcomes import mark_outcome
from datetime import timedelta
from types import SimpleNamespace
import random

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.growth import apply_exploration_exp
from apps.accounts.beginner_buff import (
    is_beginner_buff_active,
    BEGINNER_EXP_MULTIPLIER,
)

from apps.accounts.debug_mode import (
    is_debug_mode,
    get_debug_drop_rate,
)

from apps.accounts.models import Character

from .arena_engine import ArenaBattleEngine

from .arena_services import (
    challenge_arena_master,
    claim_vacant_arena_floor,
    get_arena_state,
)

from .engine.character_stats import (
    get_character_battle_status,
)

from .models import (
    Enemy,
    Skill,
    SkillPreset,
    FloorProgress,
    ArenaBattleHistory,
    MonsterBookEntry,
)

from .progression import (
    MAX_EXPLORATION_FLOOR,
    get_max_unlocked_floor,
    should_encounter_boss,
)

from .services import BattleEngine
from .drops import grant_exploration_drop
from .timeline import prepare_timeline
from .enemy_icons import enemy_image_path


# ========================================
# 探索
# ========================================

@login_required
@require_POST
@transaction.atomic
def battle(request):
    """
    探索を1回実行する。

    探索1クリック
    ↓
    敵を1体選択
    ↓
    自動戦闘を1回実行
    ↓
    戦闘ログを表示
    ↓
    勝利ならEXP獲得
    ↓
    必要ならレベルアップ
    ↓
    HP / MP全回復
    """

    # 同じキャラクターの探索処理を直列化する
    character = (
        Character.objects
        .select_for_update()
        .get(user=request.user)
    )

    # DBロック取得後の時刻でクールタイムを判定する
    now = timezone.now()

    # ========================================================
    # 探索クールタイム確認
    # デバッグモード中はCTを無視する
    # ========================================================

    if (
        not is_debug_mode(request)
        and character.exploration_cooldown_until
        and character.exploration_cooldown_until > now
    ):
        remaining = (
            character.get_exploration_cooldown_remaining()
        )

        messages.warning(
            request,
            f"探索クールタイム中です。"
            f"あと約{remaining}秒です。",
        )

        mark_outcome(request, "cooldown_rejected")
        return redirect("home")
    # ========================================================
    # 探索階層を取得
    # ========================================================

    try:
        selected_floor = int(
            request.POST.get(
                "floor",
                1,
            )
        )

    except (TypeError, ValueError):
        selected_floor = 1


    # ========================================================
    # 探索可能な階層か確認
    # ========================================================

    if not (
        1
        <= selected_floor
        <= MAX_EXPLORATION_FLOOR
    ):

        messages.error(
            request,
            "存在しない探索階層です。",
        )

        mark_outcome(request, "rejected")
        return redirect("home")


    # ========================================================
    # 階層解放チェック
    # ========================================================

    max_unlocked_floor = (
        get_max_unlocked_floor(
            character
        )
    )

    if selected_floor > max_unlocked_floor:

        messages.warning(
            request,
            (
                f"{selected_floor}階は"
                "まだ解放されていません。"
            ),
        )

        mark_outcome(request, "rejected")
        return redirect("home")


    # ========================================================
    # 階層進行データを取得
    # ========================================================

    floor_progress, created = (
        FloorProgress.objects.get_or_create(
            character=character,
            floor=selected_floor,
        )
    )


    # ========================================================
    # 探索回数を1回加算
    # ========================================================

    from apps.achievements.services import (
        record_exploration,
        unlock_and_notify,
    )

    record_exploration(character)

    floor_progress.exploration_count += 1

    floor_progress.save(
        update_fields=[
            "exploration_count",
        ]
    )


    # ========================================================
    # ボス出現判定（チケット対応）
    # ========================================================

    # チケットの効果が有効か確認
    ticket_active = character.next_exploration_boss_guaranteed

    # チケット使用中は確定、それ以外は通常のボス出現判定
    boss_encounter = (
        ticket_active
        or should_encounter_boss(floor_progress)
    )

    # ========================================================
    # 出現する敵を決定
    # ========================================================

    if boss_encounter:

        # ボス戦は1体のみ
        boss = (
            Enemy.objects.filter(
                floor=selected_floor,
                is_boss=True,
            )
            .first()
        )

        if boss is None:

            messages.error(
                request,
                "この階層のボスが登録されていません。",
            )

            mark_outcome(request, "rejected")
            return redirect("home")

        enemies = [
            boss
        ]

        # チケットの効果を消費
        if ticket_active:
            character.next_exploration_boss_guaranteed = False
            character.save(
                update_fields=["next_exploration_boss_guaranteed"]
            )

    else:

        # 通常敵を取得
        enemy_candidates = list(
            Enemy.objects.filter(
                floor=selected_floor,
                is_boss=False,
            )
        )

        if not enemy_candidates:

            messages.error(
                request,
                "この階層には敵が登録されていません。",
            )

            mark_outcome(request, "rejected")
            return redirect("home")


        # 出現数を1～3体からランダム決定
        enemy_count = random.randint(
            1,
            min(
                3,
                len(enemy_candidates),
            ),
        )


        # 同じ戦闘では同じ敵種類を重複させない
        enemies = random.sample(
            enemy_candidates,
            enemy_count,
        )


    # ========================================================
    # 探索クールタイム設定
    # ========================================================

    if is_debug_mode(request):
        cooldown_seconds = 0

    else:
        cooldown_seconds = (
            character.get_exploration_cooldown_seconds()
        )

    # 探索した時刻を保存
    character.last_explored_at = now

    # 次に探索できる時刻
    character.exploration_cooldown_until = (
        now
        + timedelta(
            seconds=cooldown_seconds
        )
    )

    character.save(
        update_fields=[
            "last_explored_at",
            "exploration_cooldown_until",
            "updated_at",
        ]
    )
    # ========================================================
    # 自動戦闘
    # ========================================================

    engine = BattleEngine(
        character,
        enemies,
        floor=selected_floor,
    )

    battle_result = engine.run()


    # ========================================================
    # モンスター図鑑
    #
    # ・戦闘した時点で発見扱い
    # ・戦闘終了時HPが0なら討伐数+1
    # ========================================================

    enemy_results = battle_result.get(
        "enemies",
        [],
    )

    for enemy, enemy_result in zip(
        enemies,
        enemy_results,
    ):

        book_entry, created = (
            MonsterBookEntry.objects.get_or_create(
                character=character,
                enemy=enemy,
            )
        )

        # HP0なら討伐成功
        if enemy_result.get("hp", 0) <= 0:

            book_entry.defeat_count += 1

            book_entry.save(
                update_fields=[
                    "defeat_count",
                ]
            )


    # ========================================================
    # ビギナーバフ
    # ========================================================

    if is_beginner_buff_active(
        character.user
    ):
        battle_result["exp_gained"] *= (
            BEGINNER_EXP_MULTIPLIER
        )


    # ========================================================
    # 敵画像を設定
    # ========================================================

    for enemy_result in battle_result.get(
        "enemies",
        [],
    ):

        enemy_result["image_path"] = (
            enemy_image_path(
                selected_floor,
                enemy_result["name"],
                boss_encounter,
            )
        )


    # ========================================================
    # 行動ごとの敵画像
    # ========================================================

    for turn in battle_result.get(
        "timeline",
        [],
    ):

        for target in turn.get(
            "opponents",
            [],
        ):

            target["image_path"] = (
                enemy_image_path(
                    selected_floor,
                    target["name"],
                    boss_encounter,
                )
            )


    # ========================================================
    # ボス戦の勝敗による階層進行更新
    # ========================================================

    if boss_encounter:

        if battle_result["winner"] == "player":

            floor_progress.boss_defeated = True

            floor_progress.save(
                update_fields=[
                    "boss_defeated",
                ]
            )

        # 勝敗にかかわらず、
        # 次のボス遭遇までの回数を数え直す
        floor_progress.exploration_count = 0

        floor_progress.save(
            update_fields=[
                "exploration_count",
            ]
        )


    # ========================================================
    # 探索ドロップ
    # ========================================================

    drop_result = None

    if battle_result["winner"] == "player":

        drop_result = (
            grant_exploration_drop(
                character=character,
                floor=selected_floor,
                debug_drop_rate=(
                    get_debug_drop_rate(
                        request
                    )
                ),
            )
        )
    # ========================================================
    # EXP / レベルアップ
    # ========================================================

    growth_result = None

    # 勝利・敗北を問わず、
    # EXPがある場合は成長処理を実行する
    if battle_result["exp_gained"] > 0:

        growth_result = apply_exploration_exp(
            character,
            battle_result["exp_gained"],
        )

    else:
        # 引き分けなどEXPがない場合も
        # 探索終了時にHP / MPを全回復する

        character.current_hp = (
            character.max_hp
        )

        character.current_mp = (
            character.max_mp
        )

        character.save(
            update_fields=[
                "current_hp",
                "current_mp",
                "updated_at",
            ]
        )

    # ========================================================
    # 戦闘画面表示
    # ========================================================

    # 実績達成判定
    unlock_and_notify(request, character)

    from django.template.response import TemplateResponse

    mark_outcome(request, "accepted")
    return TemplateResponse(
        request,
        "battle.html",
        {
            "character": character,

            # 既存画面との互換用
            "enemy": enemies[0],

            # 今回出現した敵全部
            "enemies": enemies,

            # 探索した階層
            "selected_floor": selected_floor,

            # ボス戦かどうか
            "boss_encounter": boss_encounter,

            # BattleEngineの結果全部
            "battle_result": battle_result,

            # テンプレートで扱いやすいよう
            # ログも単独で渡す
            "battle_logs": battle_result["logs"],
            "timeline": prepare_timeline(battle_result.get("timeline", [])),

            # EXP
            "exp_gained": battle_result["exp_gained"],

            # レベルアップ情報
            "growth_result": growth_result,

            # クールタイム
            "cooldown_seconds": cooldown_seconds,

            # ドロップ結果
            "drop_result": drop_result,
        },
    )


@login_required
@transaction.atomic
def tactics(request):
    from apps.accounts.models import Character
    from .skill_access import available_skills as get_available_skills
    character = Character.objects.select_for_update().get(user=request.user)

    available_skills = get_available_skills(character)

    error_message = None

    if request.method == "POST":

        # 保存前に5枠すべてチェックする
        new_presets = []

        for slot in range(1, 6):

            skill_id = request.POST.get(
                f"skill_{slot}"
            )

            use_count_value = request.POST.get(
                f"use_count_{slot}",
                "1",
            )

            # スキル未選択なら空きスロット
            if not skill_id:
                new_presets.append(
                    {
                        "slot": slot,
                        "skill": None,
                        "use_count": 1,
                    }
                )
                continue

            try:
                skill_id = int(skill_id)
                if not 0 < skill_id <= 9223372036854775807:
                    raise ValueError
            except (TypeError, ValueError):
                error_message = f"SLOT {slot} のスキルが正しくありません。"
                break

            # 現職でも永久習得でもないスキルは拒否する。
            skill = available_skills.filter(
                id=skill_id
            ).first()

            if skill is None:
                error_message = (
                    f"SLOT {slot} に使用できない"
                    "スキルが指定されています。"
                )
                break

            # パッシブは使用回数を使わない
            if skill.is_passive:
                use_count = 1

            else:
                try:
                    use_count = int(
                        use_count_value
                    )

                except (TypeError, ValueError):
                    error_message = (
                        f"SLOT {slot} の使用回数が"
                        "正しくありません。"
                    )
                    break

                if use_count < 1:
                    error_message = (
                        f"SLOT {slot} の使用回数は"
                        "1以上にしてください。"
                    )
                    break

            new_presets.append(
                {
                    "slot": slot,
                    "skill": skill,
                    "use_count": use_count,
                }
            )

        # エラーがなければDBへ保存
        if error_message is None:

            with transaction.atomic():

                for data in new_presets:

                    slot = data["slot"]
                    skill = data["skill"]

                    # 空きスロットなら既存設定を削除
                    if skill is None:

                        SkillPreset.objects.filter(
                            character=character,
                            slot=slot,
                        ).delete()

                        continue

                    SkillPreset.objects.update_or_create(
                        character=character,
                        slot=slot,
                        defaults={
                            "skill": skill,
                            "use_count": data["use_count"],
                        },
                    )

            messages.success(
                request,
                "スキルプリセットを保存しました。",
            )

            return redirect(
                "battle:tactics"
            )

    # 現在保存されているプリセット
    preset_dict = {
        preset.slot: preset
        for preset in SkillPreset.objects.filter(
            character=character
        ).select_related("skill")
    }

    # SLOT1～5を必ず画面に表示する
    preset_slots = []

    for slot in range(1, 6):
        preset_slots.append(
            {
                "slot": slot,
                "preset": preset_dict.get(
                    slot
                ),
            }
        )

    return render(
        request,
        "tactics.html",
        {
            "character": character,
            "available_skills": available_skills,
            "preset_slots": preset_slots,
            "error_message": error_message,
            "permanent_skill_ids": set(character.permanent_skills.values_list("id", flat=True)),
            "permanent_skill_count": character.permanent_skills.count(),
        },
    )

# ========================================
# 闘技場
# ========================================

@login_required
@require_POST
def arena_next_floor(request):
    """旧URLからの手動移動を止め、対戦結果による移動へ案内する。"""
    messages.info(request, "闘技場の階層は対戦結果に応じて移動します。")
    return redirect("home")


@login_required
@require_POST
def arena_battle(request):
    character = Character.objects.filter(user=request.user).first()
    if character is None:
        mark_outcome(request, "rejected")
        return redirect("accounts:character_create")

    get_arena_state(character)
    try:
        claimed = claim_vacant_arena_floor(character)
        if claimed == "claimed":
            messages.success(request, "空席のフロアマスターになりました。")
            mark_outcome(request, "arena_claimed")
            return redirect("home")
        if claimed == "already_master":
            messages.info(request, "あなたは既にこの階のフロアマスターです。")
            mark_outcome(request, "rejected")
            return redirect("home")

        result = challenge_arena_master(character)
    except ValueError as error:
        messages.warning(request, str(error))
        mark_outcome(request, "rejected")
        return redirect("home")

    # 新しく獲得した実績を通知
    for achievement in result.get("newly_unlocked_achievements", []):
        messages.success(
            request,
            f"🏆 実績獲得！ "
            f"【{achievement['rank']}】"
            f"{achievement['name']}",
            extra_tags="achievement-unlock",
        )

    # POST後は保存済みの履歴へ移動し、結果の再読込による再戦を防ぐ。
    mark_outcome(request, "accepted")
    return redirect("battle:arena_result", history_id=result["history_id"])


@login_required
@require_GET
def arena_result(request, history_id):
    character = Character.objects.filter(user=request.user).first()
    if character is None:
        return redirect("accounts:character_create")

    history = get_object_or_404(
        ArenaBattleHistory.objects.select_related("challenger", "defender"),
        pk=history_id,
        challenger=character,
    )
    return render(request, "arena_battle.html", {
        "timeline": prepare_timeline(history.battle_timeline),
        "character": character,
        "opponent": history.defender,
        "history": history,
        "arena_state": get_arena_state(character),
    })

# ========================================================
# プロフィールからのプレイヤー直接対戦
# ========================================================

@login_required
@require_POST
def profile_battle(request, character_id):

    challenger = get_object_or_404(
        Character.objects.select_related("user"),
        user=request.user,
    )

    defender = get_object_or_404(
        Character.objects.select_related("user"),
        pk=character_id,
    )

    # 自分自身とは戦えない
    if challenger.pk == defender.pk:
        messages.error(
            request,
            "自分自身とは対戦できません。",
        )

        return redirect(
            "player_detail",
            character_id=defender.pk,
        )

    # 戦闘用ステータス
    challenger_status = get_character_battle_status(
        challenger,
    )

    defender_status = get_character_battle_status(
        defender,
    )

    # ArenaBattleEngine用の仮状態
    # DBのArenaStateは変更しない
    challenger_state = SimpleNamespace(
        current_hp=challenger_status["max_hp"],
        current_mp=challenger_status["max_mp"],
    )

    defender_state = SimpleNamespace(
        current_hp=defender_status["max_hp"],
        current_mp=defender_status["max_mp"],
    )

    # PvP戦闘
    engine = ArenaBattleEngine(
        challenger,
        defender,
        challenger_state,
        defender_state,
    )

    result = engine.run()

        # ========================================
    # 勝敗判定
    # ========================================

    winner = result.get("winner")

    if winner == "challenger":
        history_result = "win"

    elif winner == "defender":
        history_result = "loss"

    else:
        history_result = "draw"


    # ========================================
    # arena_battle.html 表示用の仮履歴
    #
    # DBには保存しない
    # ========================================

    history = SimpleNamespace(
        result=history_result,

        # プロフィール対戦では階層変動なし
        floor=None,
        challenger_floor_after=None,
        defender_floor_after=None,

        # 報酬なし
        gained_exp=None,
        drop_result=None,

        # 戦闘終了時HP / MP
        challenger_hp_after=result.get(
            "challenger_hp",
            0,
        ),
        challenger_mp_after=result.get(
            "challenger_mp",
            0,
        ),
        defender_hp_after=result.get(
            "defender_hp",
            0,
        ),
        defender_mp_after=result.get(
            "defender_mp",
            0,
        ),

        battle_logs=result.get(
            "logs",
            [],
        ),

        battle_timeline=result.get(
            "timeline",
            [],
        ),
    )


    # ========================================
    # 表示用状態
    # 実際のArenaStateは変更しない
    # ========================================

    display_state = SimpleNamespace(
        floor_id="-",

        current_hp=result.get(
            "challenger_hp",
            0,
        ),

        current_mp=result.get(
            "challenger_mp",
            0,
        ),
    )


    # ========================================
    # 既存の闘技場戦闘UIを流用
    # ========================================

    return render(
        request,
        "arena_battle.html",
        {
            "timeline": prepare_timeline(
                result.get(
                    "timeline",
                    [],
                )
            ),

            "character": challenger,
            "opponent": defender,

            "history": history,
            "arena_state": display_state,

            # プロフィール対戦用フラグ
            "is_profile_battle": True,
        },
    )

    # ========================================================
# モンスター図鑑
# ========================================================

@login_required
@require_GET
def monster_book(request):

    character = Character.objects.filter(
        user=request.user,
    ).first()

    if character is None:
        return redirect(
            "accounts:character_create"
        )

    # 発見済み図鑑データ
    discovered_entries = {
        entry.enemy_id: entry
        for entry in (
            MonsterBookEntry.objects
            .filter(
                character=character,
            )
            .select_related(
                "enemy",
            )
        )
    }

    monsters = []

    for enemy in Enemy.objects.order_by(
        "floor",
        "is_boss",
        "id",
    ):

        entry = discovered_entries.get(
            enemy.pk
        )

        discovered = (
            entry is not None
        )

        monsters.append(
            {
                "enemy": enemy,
                "discovered": discovered,

                "defeat_count": (
                    entry.defeat_count
                    if entry
                    else 0
                ),

                "image_path": (
                    enemy_image_path(
                        enemy.floor,
                        enemy.name,
                        enemy.is_boss,
                    )
                    if discovered
                    else None
                ),
            }
        )

    total_count = len(monsters)

    discovered_count = sum(
        1
        for monster in monsters
        if monster["discovered"]
    )
    # ========================================================
    # レイドボス討伐数
    # ========================================================

    from apps.raid.models import RaidBattleHistory

    raid_defeat_count = (
        RaidBattleHistory.objects
        .filter(
            participant__character=character,
            participant__session__is_test=False,
            result="victory",
        )
        .count()
    )
    return render(
        request,
        "monster_book.html",
        {
            "character": character,
            "monsters": monsters,
            "total_count": total_count,
            "discovered_count": discovered_count,
            "raid_defeat_count": raid_defeat_count,
        },
    )