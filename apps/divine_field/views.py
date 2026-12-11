import json

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import (
    redirect,
    render,
)
from django.views.decorators.http import require_POST

from .cards import CARD_MASTER, build_deck

from .engine import (
    create_game,
    player_defend,
    play_card,
    pray,
    public_state,
    advance_battle,
)

from .guardians import GUARDIAN_MASTER


# =========================================================
# セッション管理
# =========================================================

SESSION_KEY = "divine_field_game_v2"


def get_game(request):
    return request.session.get(SESSION_KEY)


def save_game(request, state):
    request.session[SESSION_KEY] = state
    request.session.modified = True


def success_response(request, state):
    save_game(request, state)

    return JsonResponse({
        "success": True,
        "state": public_state(state),
    })


def error_response(message, status=400):
    return JsonResponse({
        "success": False,
        "error": message,
    }, status=status)


def read_json(request):
    try:
        data = json.loads(request.body or "{}")

        if isinstance(data, dict):
            return data

    except (ValueError, UnicodeDecodeError):
        pass

    return None


# =========================================================
# 神域戦トップページ
# =========================================================

@login_required
def index(request):

    context = {
        "card_types_count": len(CARD_MASTER),
        "deck_count": len(build_deck()),
        "guardian_count": len(GUARDIAN_MASTER),
    }

    return render(
        request,
        "divine_field/index.html",
        context,
    )

# =========================================================
# NPC戦開始
# =========================================================

@require_POST
@login_required
def start_npc_battle(request):

    npc_count_raw = request.POST.get(
        "npc_count",
        "1",
    )

    try:
        npc_count = int(
            npc_count_raw
        )

    except (TypeError, ValueError):
        return error_response(
            "NPC人数が正しくありません。"
        )

    if npc_count not in (
        1,
        2,
        3,
    ):
        return error_response(
            "NPC人数は1～3人で選択してください。"
        )

    state = create_game(
        npc_count=npc_count,
    )

    save_game(
        request,
        state,
    )

    return redirect(
        "divine_field:battle"
    )
# =========================================================
# 戦闘画面
# =========================================================

@login_required
def battle(request):

    state = get_game(request)

    if state is None:
        state = create_game()
        save_game(request, state)

    return render(
        request,
        "divine_field/battle.html",
        {
            "initial_state": public_state(state),
        },
    )


# =========================================================
# 戦闘リセット
# =========================================================

@require_POST
@login_required
def reset_battle(request):

    current_state = get_game(
        request
    )

    npc_count = 1

    if current_state:

        npc_count = current_state.get(
            "npc_count",
            1,
        )

    state = create_game(
        npc_count=npc_count,
    )

    return success_response(
        request,
        state,
    )


# =========================================================
# カード使用
# =========================================================

@require_POST
@login_required
def use_card(request):

    state = get_game(request)

    if state is None:
        return error_response(
            "対戦データがありません。"
        )

    data = read_json(request)

    if data is None:
        return error_response(
            "リクエストが正しくありません。"
        )

    card_uid = data.get("card_uid")

    if not isinstance(card_uid, str):
        return error_response(
            "カードが選択されていません。"
        )

    target_id = data.get(
        "target_id",
        "cpu",
    )

    if not isinstance(
        target_id,
        str,
    ):
        return error_response(
            "攻撃対象の指定が正しくありません。"
        )

    if not play_card(
        state,
        "player",
        card_uid,
        target_id=target_id,
    ):
        return error_response(
            "そのカードは使用できません。"
        )

    return success_response(
        request,
        state,
    )


# =========================================================
# 防御
# =========================================================

@require_POST
@login_required
def defend(request):

    state = get_game(request)

    if state is None:
        return error_response(
            "対戦データがありません。"
        )

    data = read_json(request)

    if data is None:
        return error_response(
            "リクエストが正しくありません。"
        )

    selected_uids = data.get("card_uids", [])

    if not isinstance(selected_uids, list):
        return error_response(
            "防御カードの指定が正しくありません。"
        )

    if not all(
        isinstance(uid, str)
        for uid in selected_uids
    ):
        return error_response(
            "防御カードの指定が正しくありません。"
        )

    if not player_defend(
        state,
        selected_uids,
    ):
        return error_response(
            "防御できませんでした。"
        )

    return success_response(request, state)


# =========================================================
# 祈る
# =========================================================

@require_POST
@login_required
def pray_action(request):

    state = get_game(request)

    if state is None:
        return error_response(
            "対戦データがありません。"
        )

    if not pray(state, "player"):
        return error_response(
            "今は祈れません。"
        )

    return success_response(request, state)


# =========================================================
# 戦闘進行
# =========================================================

@require_POST
@login_required
def advance_action(request):

    state = get_game(request)

    if state is None:
        return error_response(
            "対戦データがありません。"
        )

    data = read_json(request)

    if data is None:
        return error_response(
            "リクエストが正しくありません。"
        )

    expected_phase = data.get(
        "phase"
    )

    expected_turn = data.get(
        "turn_number"
    )

    # 古い画面からの進行要求を防止
    if (
        expected_phase
        != state["phase"]
        or
        expected_turn
        != state["turn_number"]
    ):
        return error_response(
            "戦闘状態が更新されています。",
            status=409,
        )

    # 戦闘を1段階だけ進める
    if not advance_battle(state):

        print(
            "[DIVINE FIELD ADVANCE ERROR]",
            "phase=",
            state.get("phase"),
            "turn=",
            state.get("turn_number"),
            "next_side=",
            state.get("next_side"),
            "winner=",
            state.get("winner"),
            "pending_attack=",
            bool(
                state.get(
                    "pending_attack"
                )
            ),
        )

        return error_response(
            "現在は戦闘を進行できません。"
        )

    return success_response(
        request,
        state,
    )