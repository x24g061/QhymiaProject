import random
from uuid import uuid4

from .cards import (
    build_deck,
    get_card,
)

from .guardians import (
    GUARDIAN_MASTER,
)


BASE_HP = 40
MAX_HP = 100

BASE_MP = 10
MAX_MP = 100

MAX_HAND = 10
INITIAL_HAND = 7
MAX_TURNS = 150

MIN_NPC_COUNT = 1
MAX_NPC_COUNT = 3

CPU_SIDE_IDS = (
    "cpu",
    "cpu_2",
    "cpu_3",
)

CARD_DRAW_POOL = [
    card["id"]
    for card in build_deck()
]


ATTRIBUTE_ADVANTAGE = {
    "fire": "grass",
    "grass": "rock",
    "rock": "water",
    "water": "fire",
    "light": "dark",
    "dark": "light",
}


# =========================================================
# 基本
# =========================================================

def _new_uid():
    return uuid4().hex[:12]


def _hand_card(card_id):

    return {
        "uid": _new_uid(),
        "card_id": card_id,
    }

def normalize_npc_count(value):

    try:
        value = int(value)

    except (TypeError, ValueError):
        return MIN_NPC_COUNT

    return max(
        MIN_NPC_COUNT,
        min(
            MAX_NPC_COUNT,
            value,
        ),
    )


def get_cpu_sides(state):

    cpu_sides = state.get(
        "cpu_sides"
    )

    if not cpu_sides:
        return ["cpu"]

    return [
        side
        for side in cpu_sides
        if side in CPU_SIDE_IDS
    ]


def get_alive_cpu_sides(state):

    return [
        side
        for side in get_cpu_sides(state)
        if state.get(
            f"{side}_hp",
            0,
        )
        > 0
    ]


def get_attack_target_sides(
    state,
    attacker,
):

    targets = []

    # ------------------------------
    # プレイヤー
    # 自分自身も攻撃対象にできる
    # ------------------------------
    if attacker == "player":

        if state.get(
            "player_hp",
            0,
        ) > 0:

            targets.append(
                "player"
            )

    # ------------------------------
    # CPU
    # プレイヤーを攻撃対象にできる
    # ------------------------------
    else:

        if state.get(
            "player_hp",
            0,
        ) > 0:

            targets.append(
                "player"
            )

    # ------------------------------
    # 生存CPU
    # CPU自身だけは対象外
    # ------------------------------
    for cpu_side in get_alive_cpu_sides(
        state
    ):

        if cpu_side != attacker:
            targets.append(
                cpu_side
            )

    return targets
def get_side_name(side):

    names = {
        "player": "あなた",
        "cpu": "CPU 1",
        "cpu_2": "CPU 2",
        "cpu_3": "CPU 3",
    }

    return names.get(
        side,
        side,
    )

def get_next_battle_side(
    state,
    current_side,
):

    battle_order = [
        "player",
        *get_cpu_sides(state),
    ]

    if current_side not in battle_order:
        current_side = "player"

    current_index = (
        battle_order.index(
            current_side
        )
    )

    for offset in range(
        1,
        len(battle_order) + 1,
    ):

        candidate = battle_order[
            (
                current_index
                + offset
            )
            % len(battle_order)
        ]

        if candidate == "player":

            if state.get(
                "player_hp",
                0,
            ) > 0:
                return candidate

            continue

        if state.get(
            f"{candidate}_hp",
            0,
        ) > 0:
            return candidate

    return None


def get_turn_limit(state):
    return MAX_TURNS


def get_guardian(guardian_id):

    for guardian in GUARDIAN_MASTER:

        if guardian["id"] == guardian_id:
            return guardian

    return None

def get_guardian_passive_id(guardian):
    """
    守護神のパッシブIDを取得する。

    新仕様:
        guardian["passive"]["id"]

    旧仕様:
        guardian["effect"]

    移行途中でも動くように旧形式も一時的に対応する。
    """
    if not guardian:
        return None

    passive = guardian.get("passive")

    if isinstance(passive, dict):
        return passive.get("id")

    return guardian.get("effect")

def serialize_hand(hand):

    result = []

    for entry in hand:

        card = get_card(
            entry["card_id"]
        )

        if card is None:
            continue

        result.append(
            {
                **entry,
                **card,
            }
        )

    return result


# =========================================================
# 山札
# =========================================================

def draw_cards(
    state,
    side,
    count,
):

    hand = state[
        f"{side}_hand"
    ]

    drawn = 0

    while (
        drawn < count
        and len(hand) < MAX_HAND
    ):

        card_id = random.choice(
            CARD_DRAW_POOL
        )

        hand.append(
            _hand_card(card_id)
        )

        drawn += 1

    return drawn

# =========================================================
# 新規ゲーム
# =========================================================

def create_game(
    npc_count=1,
):

    npc_count = normalize_npc_count(
        npc_count
    )

    cpu_sides = list(
        CPU_SIDE_IDS[
            :npc_count
        ]
    )

    state = {
        "npc_count":
            npc_count,

        "cpu_sides":
            cpu_sides,

        "turn_side":
            None,

        "player_hp": BASE_HP,
        "player_mp": BASE_MP,

        "cpu_hp": BASE_HP,
        "cpu_mp": BASE_MP,

        "player_hand": [],
        "cpu_hand": [],

        "discard": [],

        # 最初は守護神なし
        "player_guardian": None,
        "cpu_guardian": None,

        "phase": None,

        "pending_attack": None,

        "winner": None,

        "turn_number": 0,

        "player_revive": False,
        "cpu_revive": False,

        "player_first_damage_guard": False,
        "cpu_first_damage_guard": False,

        "player_low_hp_guardian_used": False,
        "cpu_low_hp_guardian_used": False,

        "player_attack_down": 0,
        "cpu_attack_down": 0,

        "guardian_skill_event": None,
        "guardian_skill_event_id": 0,

                # 守護神 個人スキル用
        "player_next_attack_bonus": 0,
        "cpu_next_attack_bonus": 0,

        "player_next_damage_reduction": 0,
        "cpu_next_damage_reduction": 0,

        "player_iron_wall": False,
        "cpu_iron_wall": False,

        "player_next_damage_nullify": False,
        "cpu_next_damage_nullify": False,

        "player_counter_damage": 0,
        "cpu_counter_damage": 0,

        "player_regeneration_turns": 0,
        "cpu_regeneration_turns": 0,

        "player_last_used_card_id": None,
        "cpu_last_used_card_id": None,

        "player_last_used_attribute": None,
        "cpu_last_used_attribute": None,

                # 回帰の時計専用
        # 直前の自分の行動で使用したカード
        "player_reincarnation_source_card_id": None,
        "cpu_reincarnation_source_card_id": None,

        "player_guardian_skill_block_turns": 0,
        "cpu_guardian_skill_block_turns": 0,
        "player_blocked_card_uid": None,
        "cpu_blocked_card_uid": None,

        "player_blocked_card_turns": 0,
        "cpu_blocked_card_turns": 0,

        "player_poison_turns": 0,
        "cpu_poison_turns": 0,

        "log": [
            "神域戦が開始されました。",
            (
                f"CPU {npc_count}体との"
                "対戦が開始されました。"
            ),
        ],
    }

        # ------------------------------
    # 追加CPUの初期状態
    # ------------------------------

    for cpu_side in cpu_sides[1:]:

        state.update({
            f"{cpu_side}_hp":
                BASE_HP,

            f"{cpu_side}_mp":
                BASE_MP,

            f"{cpu_side}_hand":
                [],

            f"{cpu_side}_guardian":
                None,

            f"{cpu_side}_revive":
                False,

            f"{cpu_side}_first_damage_guard":
                False,

            f"{cpu_side}_low_hp_guardian_used":
                False,

            f"{cpu_side}_attack_down":
                0,

            f"{cpu_side}_next_attack_bonus":
                0,

            f"{cpu_side}_next_damage_reduction":
                0,

            f"{cpu_side}_iron_wall":
                False,

            f"{cpu_side}_next_damage_nullify":
                False,

            f"{cpu_side}_counter_damage":
                0,

            f"{cpu_side}_regeneration_turns":
                0,

            f"{cpu_side}_last_used_card_id":
                None,

            f"{cpu_side}_last_used_attribute":
                None,

            f"{cpu_side}_reincarnation_source_card_id":
                None,

            f"{cpu_side}_guardian_skill_block_turns":
                0,

            f"{cpu_side}_blocked_card_uid":
                None,

            f"{cpu_side}_blocked_card_turns":
                0,

            f"{cpu_side}_poison_turns":
                0,
        })

    draw_cards(
        state,
        "player",
        INITIAL_HAND,
    )

    for cpu_side in cpu_sides:

        draw_cards(
            state,
            cpu_side,
            INITIAL_HAND,
        )

    # ------------------------------
    # 先攻決定
    # ------------------------------

    if random.choice(
        [
            True,
            False,
        ]
    ):

        state["phase"] = "player_turn"

        state["log"].append(
            "あなたが先攻です。"
        )

        begin_turn(
            state,
            "player",
        )

    else:

        state["phase"] = "cpu_turn"

        state["log"].append(
            "CPUが先攻です。"
        )

        begin_turn(
            state,
            "cpu",
        )


    return state

# =========================================================
# 守護神選択
# =========================================================

def choose_guardian(
    state,
    guardian_id,
):

    if (
        state["phase"]
        != "guardian_select"
    ):

        return False


    if (
        guardian_id
        not in
        state[
            "guardian_candidates"
        ]
    ):

        return False


    state["player_guardian"] = (
        guardian_id
    )


    cpu_candidates = [
        guardian["id"]
        for guardian
        in GUARDIAN_MASTER
        if guardian["id"]
        != guardian_id
    ]


    state["cpu_guardian"] = (
        random.choice(
            cpu_candidates
        )
    )


    apply_start_guardian(
        state,
        "player",
    )

    apply_start_guardian(
        state,
        "cpu",
    )


    player_guardian = (
        get_guardian(
            state[
                "player_guardian"
            ]
        )
    )

    cpu_guardian = (
        get_guardian(
            state[
                "cpu_guardian"
            ]
        )
    )


    state["log"].append(
        f"あなたの守護神："
        f"{player_guardian['name']}"
    )

    state["log"].append(
        f"CPUの守護神："
        f"{cpu_guardian['name']}"
    )


    if random.choice(
        [
            True,
            False,
        ]
    ):

        state["phase"] = (
            "player_turn"
        )

        state["log"].append(
            "あなたが先攻です。"
        )

        begin_turn(
            state,
            "player",
        )

    else:

        state["phase"] = (
            "cpu_turn"
        )

        state["log"].append(
            "CPUが先攻です。"
        )

        begin_turn(
            state,
            "cpu",
        )

        run_cpu_turn(state)

    return True

def summon_random_guardian(
    state,
    side,
):

    current_guardian_id = state.get(
        f"{side}_guardian"
    )

    candidates = [
        guardian
        for guardian in GUARDIAN_MASTER
        if guardian["id"]
        != current_guardian_id
    ]

    if not candidates:
        candidates = GUARDIAN_MASTER

    guardian = random.choice(
        candidates
    )

    # 前の守護神に紐づく一時効果を解除
    state[
        f"{side}_first_damage_guard"
    ] = False

    state[
        f"{side}_low_hp_guardian_used"
    ] = False

    state[
        f"{side}_guardian"
    ] = guardian["id"]

    actor_name = (
        "あなた"
        if side == "player"
        else "CPU"
    )

    state["log"].append(
        f"{actor_name}の神託の祭具が輝いた！"
    )

    state["log"].append(
        f"守護神「{guardian['name']}」が降臨！"
    )

    # 守護神の召喚時効果
    apply_start_guardian(
        state,
        side,
    )

    return guardian
# =========================================================
# 守護神開始効果
# =========================================================

def apply_start_guardian(
    state,
    side,
):

    guardian = get_guardian(
        state[
            f"{side}_guardian"
        ]
    )

    if not guardian:
        return

    effect = get_guardian_passive_id(
        guardian
    )

    # ネレイス
    if (
        effect
        == "starting_mp_plus_3"
    ):

        state[
            f"{side}_mp"
        ] += 3

    # ガルド
    if (
        effect
        == "first_damage_minus_4"
    ):

        state[
            f"{side}_first_damage_guard"
        ] = True

# =========================================================
# ターン開始
# =========================================================

def begin_turn(
    state,
    side,
):

    if state["winner"]:
        return

    state["turn_side"] = side


    state["turn_number"] += 1

        # ------------------------------
    # 黒蝕 使用不能ターン管理
    # ------------------------------

    blocked_turns_key = (
        f"{side}_blocked_card_turns"
    )

    if state[
        blocked_turns_key
    ] > 0:

        state[
            blocked_turns_key
        ] -= 1

        if (
            state[
                blocked_turns_key
            ] == 0
        ):

            state[
                f"{side}_blocked_card_uid"
            ] = None

        # ------------------------------
    # 再生
    # ------------------------------

    regeneration_key = (
        f"{side}_regeneration_turns"
    )

    if state[
        regeneration_key
    ] > 0:

        recovered = heal(
            state,
            side,
            1,
        )

        state[
            regeneration_key
        ] -= 1

        state["log"].append(
            (
                "あなた"
                if side == "player"
                else "CPU"
            )
            + f"は再生でHP{recovered}回復。"
        )


        


    # ------------------------------
    # 毒
    # ------------------------------

    poison_key = (
        f"{side}_poison_turns"
    )

    if state[poison_key] > 0:

        state[
            f"{side}_hp"
        ] -= 1

        state[
            poison_key
        ] -= 1

        state["log"].append(
            (
                "あなた"
                if side == "player"
                else "CPU"
            )
            + "は毒で1ダメージ。"
        )


    check_defeat(
        state,
        side,
    )


    if state["winner"]:
        return


    # ------------------------------
    # 守護神定期効果
    # ------------------------------

    guardian = get_guardian(
        state[
            f"{side}_guardian"
        ]
    )


    if guardian:

        effect = get_guardian_passive_id(
            guardian
        )

        # ユグドラ

        if (
            effect
            == "heal_every_5_turns"
            and
            state["turn_number"]
            % 5
            == 0
        ):

            heal(
                state,
                side,
                2,
            )

            state["log"].append(
                (
                    "あなた"
                    if side == "player"
                    else "CPU"
                )
                + "はユグドラの力で"
                "HP2回復。"
            )


        # アポカリプス

        if (
            effect
            == "chaos_every_3_turns"
            and
            state["turn_number"]
            % 3
            == 0
        ):

            activate_apocalypse_guardian(
                state
            )


# =========================================================
# 属性
# =========================================================

def attribute_bonus(
    card_attribute,
    defender_guardian_id,
):

    guardian = (
        get_guardian(
            defender_guardian_id
        )
    )

    if not guardian:
        return 0


    defender_attribute = (
        guardian["attribute"]
    )


    if (
        ATTRIBUTE_ADVANTAGE.get(
            card_attribute
        )
        == defender_attribute
    ):

        return 2

    return 0


# =========================================================
# 守護神 攻撃補正
# =========================================================

def guardian_attack_bonus(
    state,
    side,
    card,
):

    guardian = get_guardian(
        state[
            f"{side}_guardian"
        ]
    )

    if not guardian:
        return 0

    effect = get_guardian_passive_id(
        guardian
    )

    # イグニス
    if (
        effect
        == "fire_attack_plus_1"
        and
        card.get(
            "attribute"
        )
        == "fire"
    ):

        return 1

    return 0

# =========================================================
# 回復
# =========================================================

def heal(
    state,
    side,
    amount,
):

    key = f"{side}_hp"

    before = state[key]

    state[key] = min(
        MAX_HP,
        state[key] + amount,
    )

    return (
        state[key] - before
    )


def restore_mp(
    state,
    side,
    amount,
):

    key = f"{side}_mp"

    state[key] += amount


# =========================================================
# 手札
# =========================================================

def find_hand_entry(
    state,
    side,
    uid,
):

    for entry in (
        state[
            f"{side}_hand"
        ]
    ):

        if entry["uid"] == uid:
            return entry

    return None


def remove_hand_card(
    state,
    side,
    uid,
):

    hand = state[
        f"{side}_hand"
    ]

    for index, entry in enumerate(
        hand
    ):

        if entry["uid"] == uid:

            removed = hand.pop(index)

            state[
                "discard"
            ].append(
                removed[
                    "card_id"
                ]
            )

            return removed

    return None


# =========================================================
# 使用可能判定
# =========================================================

def card_can_be_used(
    state,
    side,
    card,
):

    if (
        card["type"]
        == "defense"
    ):

        return False

    mp_cost = card.get(
        "mp_cost",
        0,
    )

    if (
        state[
            f"{side}_mp"
        ]
        < mp_cost
    ):

        return False

    # ------------------------------
    # 回帰の時計
    # 直前の自分の行動で使用したカードが
    # 捨て札にある場合のみ使用可能
    # ------------------------------

    if (
        card.get("effect")
        == "recover_discard"
    ):

        source_card_id = state.get(
            f"{side}_reincarnation_source_card_id"
        )

        if not source_card_id:
            return False

        # 回帰の時計自身は回収不可
        if (
            source_card_id
            == "reincarnation_clock"
        ):
            return False

                # 対象が捨て札に存在しない場合は使用不可
        if (
            source_card_id
            not in state["discard"]
        ):
            return False

    # ここまでの使用条件をすべて満たしていれば使用可能
    return True


# =========================================================
# カード使用
# =========================================================

def play_card(
    state,
    side,
    uid,
    target_id=None,
):

    expected_phase = (
        "player_turn"
        if side == "player"
        else "cpu_turn"
    )

    if (
        state["phase"]
        != expected_phase
    ):

        return False


    entry = find_hand_entry(
        state,
        side,
        uid,
    )

    if not entry:
        return False


    # ------------------------------
    # 黒蝕：使用不能カード判定
    # ------------------------------

    blocked_uid = state.get(
        f"{side}_blocked_card_uid"
    )

    if (
        blocked_uid
        and
        entry["uid"] == blocked_uid
    ):

        state["log"].append(
            "黒蝕の影響でそのカードは使用できない。"
        )

        return False


    card = get_card(
        entry["card_id"]
    )

    if not card:
        return False


    if not card_can_be_used(
        state,
        side,
        card,
    ):

        return False

    # ------------------------------
    # 攻撃対象検証
    # ------------------------------

    if card.get("attack"):

        target_sides = (
            get_attack_target_sides(
                state,
                side,
            )
        )

        if not target_sides:
            return False

        if target_id is None:

            if side == "player":
                target_id = target_sides[0]

            else:
                target_id = random.choice(
                    target_sides
                )

        if target_id not in target_sides:
            return False

        # ------------------------------
    # 対象指定カード
    # 回復 / 神託の祭具
    # ------------------------------

    is_targetable_support = (
        bool(card.get("heal"))
        or
        card.get("effect")
        == "summon_random_guardian"
    )

    if is_targetable_support:

        target_sides = [
            "player",
            *get_alive_cpu_sides(state),
        ]

        # 対象未指定時は使用者自身
        if target_id is None:
            target_id = side

        # 死亡済み・存在しない対象は使用不可
        if target_id not in target_sides:
            return False

    # ------------------------------
    # MP消費
    # ------------------------------

    mp_cost = card.get(
        "mp_cost",
        0,
    )

    state[
        f"{side}_mp"
    ] -= mp_cost

    # 使用カードを手札から削除
    remove_hand_card(
        state,
        side,
        uid,
    )

    actor_name = (
        "あなた"
        if side == "player"
        else get_side_name(side)
    )

    state["log"].append(
        f"{actor_name}は"
        f"「{card['name']}」を使用。"
    )

    # ------------------------------
    # 回帰の時計
    # 直前の自分の行動で使ったカードを退避
    # ------------------------------

    if (
        card.get("effect")
        == "recover_discard"
    ):

        state[
            f"{side}_reincarnation_recover_card_id"
        ] = state.get(
            f"{side}_reincarnation_source_card_id"
        )

    # 今回使用したカードを
    # 次回の回帰の時計の対象として記録
    state[
        f"{side}_reincarnation_source_card_id"
    ] = card["id"]

    # ------------------------------
    # 守護神個人スキル用
    # 最後に使用したカードを記録
    # ------------------------------

    state[
        f"{side}_last_used_card_id"
    ] = card["id"]

    state[
        f"{side}_last_used_attribute"
    ] = card.get(
        "attribute",
        "neutral",
    )

    apply_nox(
        state,
        side,
        card,
    )

    state["last_action"] = {
        "side": side,
        "card": card.copy(),
        "message": (
            f"{actor_name}は"
            f"「{card['name']}」を使用！"
        ),
    }


    # ------------------------------
    # 攻撃
    # ------------------------------

    if card.get("attack"):

        create_attack(
            state,
            side,
            card,
            target_id=target_id,
        )

        return True
        # ------------------------------
    # 回復
    # 選択TARGETを回復
    # ------------------------------

    if card.get(
        "heal"
    ):

        heal_target = (
            target_id
            if target_id is not None
            else side
        )

        recovered = heal(
            state,
            heal_target,
            card["heal"],
        )

        target_name = (
            "あなた"
            if heal_target == "player"
            else get_side_name(
                heal_target
            )
        )

        state["log"].append(
            f"{actor_name}は"
            f"{target_name}を"
            f"HP{recovered}回復。"
        )

    # ------------------------------
    # MP回復
    # ------------------------------

    if card.get(
        "mp_restore"
    ):

        restore_mp(
            state,
            side,
            card[
                "mp_restore"
            ],
        )

        state["log"].append(
            f"{actor_name}は"
            f"MP{card['mp_restore']}回復。"
        )


    # ------------------------------
    # 追加ドロー
    # ------------------------------

    if card.get(
        "draw"
    ):

        draw_cards(
            state,
            side,
            card["draw"],
        )


    # ------------------------------
    # 神器 / 特殊
    # ------------------------------

    resolve_non_attack_effect(
        state,
        side,
        card,
        target_id=target_id,
    )

    # 悪魔期：アイテム使用時にランダムな効果
    if (
        state["turn_number"] > 50
        and card.get("type") == "item"
    ):
        consequence = random.choice(
            ["damage", "heal", "mp", "draw"]
        )

        if consequence == "damage":
            amount = random.randint(1, 5)
            state[f"{side}_hp"] = max(
                0,
                state[f"{side}_hp"] - amount,
            )

            state["log"].append(
                f"悪魔期の影響で{actor_name}は"
                f"{amount}ダメージを受けた！"
            )

            check_defeat(state, side)

        elif consequence == "heal":
            amount = random.randint(1, 5)
            recovered = heal(state, side, amount)

            state["log"].append(
                f"悪魔期の影響で{actor_name}は"
                f"HPを{recovered}回復した。"
            )

        elif consequence == "mp":
            amount = random.randint(1, 3)
            restore_mp(state, side, amount)

            state["log"].append(
                f"悪魔期の影響で{actor_name}は"
                f"MPを{amount}回復した。"
            )

        else:
            draw_cards(state, side, 1)

            state["log"].append(
                f"悪魔期の影響で{actor_name}は"
                "カードを1枚引いた。"
            )

        if state["winner"]:
            return True
    # 使用した1枚補充

    draw_cards(
        state,
        side,
        1,
    )


    finish_action(
        state,
        side,
    )

    return True


# =========================================================
# 攻撃生成
# =========================================================

def create_attack(
    state,
    side,
    card,
    target_id=None,
):

    target_sides = (
        get_attack_target_sides(
            state,
            side,
        )
    )

    if not target_sides:
        return False

    if target_id is None:

        if side == "player":
            target_id = target_sides[0]

        else:
            target_id = random.choice(
                target_sides
            )

    if target_id not in target_sides:
        return False

    defender = target_id

    damage = card.get(
        "attack",
        0,
    )


    damage += attribute_bonus(
        card.get(
            "attribute"
        ),
        state[
            f"{defender}_guardian"
        ],
    )


    damage += guardian_attack_bonus(
        state,
        side,
        card,
    )

        # 守護神個人スキル：次回攻撃強化
    attack_bonus_key = (
        f"{side}_next_attack_bonus"
    )

    if (
        state[
            attack_bonus_key
        ]
        > 0
    ):

        damage += state[
            attack_bonus_key
        ]

        state["log"].append(
            (
                "あなた"
                if side == "player"
                else "CPU"
            )
            + "の攻撃が守護神の力で強化された！"
        )

        state[
            attack_bonus_key
        ] = 0


    attack_down_key = (
        f"{side}_attack_down"
    )


    if (
        state[
            attack_down_key
        ]
        > 0
    ):

        damage = max(
            0,
            damage
            - state[
                attack_down_key
            ],
        )

        state[
            attack_down_key
        ] = 0


    # 暗殺者の短剣

    if (
        card.get("effect")
        == "critical_20"
        and
        random.random()
        < 0.20
    ):

        damage += 3

        state["log"].append(
            "暗殺者の短剣が急所を捉えた！"
        )


    # アポカリプスの欠片
    if (
        card.get("effect")
        == "apocalypse_damage"
    ):

        damage = random.choices(
            [3, 6, 9],
            weights=[
                50,
                35,
                15,
            ],
            k=1,
        )[0]

            # ------------------------------
    # 毒霧：受ける攻撃ダメージ+1
    # ------------------------------

    if (
        state.get(
            f"{defender}_poison_turns",
            0,
        )
        > 0
    ):

        damage += 1

        state["log"].append(
                get_side_name(
                defender
            )
            + "は毒霧の影響で"
            "受ける攻撃ダメージが1増加した。"
        )


    state[
        "pending_attack"
    ] = {
        "attacker":
            side,

        "defender":
            defender,

        "target_id":
            target_id,

        "damage":
            damage,

        "attribute":
            card.get(
                "attribute",
                "neutral",
            ),

        "pierce":
            card.get(
                "defense_pierce",
                0,
            ),

        "defense_down": (
            1
            if card.get("effect")
            == "defense_down_1"
            else 0
        ),

        "card_name":
            card["name"],

        "card_effect":
            card.get(
                "effect"
            ),
    }


    if side == "player":

        state["phase"] = (
            "player_action"
        )

    else:

        state["phase"] = (
            "cpu_action"
        )


def defense_card_matches_attack(
    card,
    attack_attribute,
):
    """
    属性攻撃に対して使用可能な防御カードか判定する。

    無属性攻撃:
        すべての防御カードを使用可能

    属性攻撃:
        同じ属性の防御カードのみ使用可能
    """

    attack_attribute = (
        attack_attribute
        or "neutral"
    )

    defense_attribute = (
        card.get("attribute")
        or "neutral"
    )

    if attack_attribute == "neutral":
        return True

    return (
        defense_attribute
        == attack_attribute
    )



# =========================================================
# 防御値
# =========================================================

def get_defense_value(
    card,
    attack_attribute,
):

    if (
        card.get("effect")
        == "dark_defense_7"
        and
        attack_attribute
        == "dark"
    ):

        return 7


    return card.get(
        "defense",
        0,
    )


# =========================================================
# CPU防御
# =========================================================

def cpu_defend(state):

    attack = state.get(
        "pending_attack"
    )

    if not attack:
        return False

    defender = attack.get(
        "defender"
    )

    if (
        defender
        not in get_cpu_sides(state)
    ):
        return False

    cpu_hand = state[
        f"{defender}_hand"
    ]

    defenses = []

    for entry in cpu_hand:

        card = get_card(
            entry["card_id"]
        )

        if (
            card
            and
            card["type"]
            == "defense"
            and
            defense_card_matches_attack(
                card,
                attack["attribute"],
            )
            and
            state[
                f"{defender}_mp"
            ]
            >= card.get(
                "mp_cost",
                0,
            )
        ):

            defenses.append(
                (
                    entry,
                    card,
                    get_defense_value(
                        card,
                        attack[
                            "attribute"
                        ],
                    ),
                )
            )

    defenses.sort(
        key=lambda item:
            item[2],
        reverse=True,
    )

    selected = []

    total = 0

    # 小さい攻撃は盾を温存
    if attack["damage"] >= 4:

        for entry, card, value in defenses:

            selected.append(
                entry["uid"]
            )

            total += value

            if (
                total
                >= attack["damage"]
            ):
                break

    return resolve_defense(
        state,
        defender,
        selected,
    )
# =========================================================
# プレイヤー防御
# =========================================================

def player_defend(
    state,
    selected_uids,
):

    if (
        state["phase"]
        != "player_defense"
    ):

        return False


    return resolve_defense(
        state,
        "player",
        selected_uids,
    )


# =========================================================
# 防御解決
# =========================================================

def resolve_defense(
    state,
    defender,
    selected_uids,
):

    attack = state[
        "pending_attack"
    ]


    if not attack:
        return False


    if (
        attack["defender"]
        != defender
    ):

        return False


    total_defense = 0

    reflected = 0

    used_count = 0


    for uid in selected_uids:

        entry = find_hand_entry(
            state,
            defender,
            uid,
        )


        if not entry:
            continue


        card = get_card(
            entry[
                "card_id"
            ]
        )


        if (
            not card
            or
            card["type"]
            != "defense"
        ):
            continue


        if not defense_card_matches_attack(
            card,
            attack["attribute"],
        ):
            continue


        mp_cost = card.get(
            "mp_cost",
            0,
        )


        if (
            state[
                f"{defender}_mp"
            ]
            < mp_cost
        ):
            continue


        state[
            f"{defender}_mp"
        ] -= mp_cost


        value = get_defense_value(
            card,
            attack[
                "attribute"
            ],
        )


        total_defense += value


        if (
            card.get("effect")
            == "reflect_1"
        ):

            reflected += 1


        remove_hand_card(
            state,
            defender,
            uid,
        )

        used_count += 1


    total_defense = max(
        0,
        total_defense
        - attack.get(
            "defense_down",
            0,
        ),
    )


    effective_defense = max(
        0,
        total_defense
        - attack.get(
            "pierce",
            0,
        ),
    )


    damage = max(
        0,
        attack["damage"]
        - effective_defense,
    )


    apply_damage(
        state,
        defender,
        damage,
    )


    attacker = (
        attack["attacker"]
    )

        # 守護神個人スキル：岩砕反撃
    counter_key = (
        f"{defender}_counter_damage"
    )

    if (
        damage > 0
        and
        state[
            counter_key
        ] > 0
    ):

        counter_damage = state[
            counter_key
        ]

        state[
            counter_key
        ] = 0

        apply_damage(
            state,
            attacker,
            counter_damage,
        )

        state["log"].append(
            get_side_name(
    defender
)
            + f"の岩砕反撃！"
            f"{counter_damage}ダメージを返した。"
        )


    if (
        damage > 0
        and reflected > 0
    ):

        apply_damage(
            state,
            attacker,
            reflected,
        )

        state["log"].append(
            f"反射で{reflected}ダメージ！"
        )


    state["log"].append(
        get_side_name(
    defender
)
+ f"は{damage}ダメージを受けた。"
    )


    attack_effect = (
        attack.get(
            "card_effect"
        )
    )


    if (
        damage > 0
        and
        attack_effect
        == "next_attack_down_2"
    ):

        state[
            f"{defender}_attack_down"
        ] = 2

    # 聖光の杖

    if (
        damage > 0
        and
        attack_effect
        == "heal_on_hit_1"
    ):

        heal(
            state,
            attacker,
            1,
        )


    # 深淵剣

    if (
        attack_effect
        == "self_damage_1"
    ):

        apply_damage(
            state,
            attacker,
            1,
        )


    check_defeat(
        state,
        defender,
    )

    check_defeat(
        state,
        attacker,
    )


    state[
        "pending_attack"
    ] = None


    # 防御で使った枚数補充

    draw_cards(
        state,
        defender,
        used_count,
    )


    # 攻撃側のカード1枚補充

    draw_cards(
        state,
        attacker,
        1,
    )


    if state["winner"]:
        return True


    finish_action(
        state,
        attacker,
    )

    return True


# =========================================================
# ダメージ
# =========================================================

def apply_damage(
    state,
    side,
    damage,
):

    if damage <= 0:
        return

            # 守護神個人スキル：天護
    nullify_key = (
        f"{side}_next_damage_nullify"
    )

    if state[
        nullify_key
    ]:

        state[
            nullify_key
        ] = False

        state["log"].append(
            (
                "あなた"
                if side == "player"
                else "CPU"
            )
            + "は天護によってダメージを無効化した！"
        )

        return


    guard_key = (
        f"{side}_first_damage_guard"
    )


    if state[guard_key]:

        damage = max(
            0,
            damage - 4,
        )

        state[
            guard_key
        ] = False

        state["log"].append(
            (
                "あなた"
                if side == "player"
                else "CPU"
            )
            + "はガルドの守護で"
            "ダメージを4軽減。"
        )


    # ここに追加
    # 守護神個人スキル：岩壁
    reduction_key = (
        f"{side}_next_damage_reduction"
    )

    if state[
        reduction_key
    ] > 0:

        reduction = state[
            reduction_key
        ]

        damage = max(
            0,
            damage - reduction,
        )

        state[
            reduction_key
        ] = 0

        state["log"].append(
            (
                "あなた"
                if side == "player"
                else "CPU"
            )
            + f"は岩壁でダメージを{reduction}軽減。"
        )


    # 守護神個人スキル：鉄壁
    iron_wall_key = (
        f"{side}_iron_wall"
    )

    if state[
        iron_wall_key
    ]:

        damage //= 2

        state[
            iron_wall_key
        ] = False

        state["log"].append(
            (
                "あなた"
                if side == "player"
                else "CPU"
            )
            + "は鉄壁でダメージを半減した。"
        )

    # HPは0未満にならない
    hp_key = f"{side}_hp"

    state[
        hp_key
    ] = max(
        0,
        state[hp_key] - damage,
    )


    check_low_hp_guardian(
        state,
        side,
    )

# =========================================================
# セレスティア守護神
# =========================================================

def check_low_hp_guardian(
    state,
    side,
):

    guardian = get_guardian(
        state[
            f"{side}_guardian"
        ]
    )

    if not guardian:
        return

    effect = get_guardian_passive_id(
        guardian
    )

    used_key = (
        f"{side}_low_hp_guardian_used"
    )

    if (
        effect
        == "low_hp_heal_4"
        and
        state[
            f"{side}_hp"
        ]
        <= 10
        and
        not state[
            used_key
        ]
    ):

        state[
            used_key
        ] = True

        heal(
            state,
            side,
            4,
        )

        state["log"].append(
            (
                "あなた"
                if side == "player"
                else "CPU"
            )
            + "をセレスティアが"
            "癒した。HP4回復。"
        )

# =========================================================
# 敗北判定
# =========================================================

def check_defeat(
    state,
    side,
):

    hp_key = f"{side}_hp"

    if state[hp_key] > 0:
        return


    revive_key = (
        f"{side}_revive"
    )


    if state[
        revive_key
    ]:

        state[
            revive_key
        ] = False

        state[
            hp_key
        ] = 5

        state["log"].append(
            (
                "あなた"
                if side == "player"
                else "CPU"
            )
            + "はセレスティアの羽で"
            "復活した！"
        )

        return


        # プレイヤー敗北
    if side == "player":

        state["winner"] = "cpu"
        state["phase"] = "finished"

        return

    # CPUが1体倒された
    if side in get_cpu_sides(state):

        state[
            f"{side}_hp"
        ] = 0

        state["log"].append(
            f"{get_side_name(side)}を倒した！"
        )

        # まだ生存CPUがいる場合は続行
        if get_alive_cpu_sides(state):
            return

        # CPU全員撃破
        state["winner"] = "player"
        state["phase"] = "finished"

        state["log"].append(
            "すべてのCPUを倒した！"
        )

        return


# =========================================================
# 非攻撃特殊効果
# =========================================================

def resolve_non_attack_effect(
    state,
    side,
    card,
    target_id=None,
):

    effect = card.get(
        "effect"
    )

    # ------------------------------
    # 回帰の時計
    # 直前の自分のターンに使用したカードを戻す
    # ------------------------------

    if (
        effect
        == "recover_discard"
    ):

        recover_card_id = state.pop(
            f"{side}_reincarnation_recover_card_id",
            None,
        )

        if not recover_card_id:
            return

        # 回帰の時計自身は回収不可
        if (
            recover_card_id
            == "reincarnation_clock"
        ):
            return

        hand = state[
            f"{side}_hand"
        ]

        # 念のため手札上限を確認
        if len(hand) >= MAX_HAND:

            state["log"].append(
                "回帰の時計が発動したが、"
                "手札が上限のためカードを戻せなかった。"
            )

            return

        # 対象カードが捨て札に存在するか確認
        if (
            recover_card_id
            not in state["discard"]
        ):

            state["log"].append(
                "回帰の時計が発動したが、"
                "戻せるカードが捨て札になかった。"
            )

            return

        # 捨て札から削除
        state["discard"].remove(
            recover_card_id
        )

        # 手札へ戻す
        hand.append(
            _hand_card(
                recover_card_id
            )
        )

        recovered_card = get_card(
            recover_card_id
        )

        recovered_name = (
            recovered_card["name"]
            if recovered_card
            else recover_card_id
        )

        state["log"].append(
            f"回帰の時計により"
            f"「{recovered_name}」が手札へ戻った！"
        )

        return

        # ------------------------------
    # 神託の祭具
    # 選択TARGETに守護神を付与
    # ------------------------------

    if (
        effect
        == "summon_random_guardian"
    ):

        guardian_target = (
            target_id
            if target_id is not None
            else side
        )

        summon_random_guardian(
            state,
            guardian_target,
        )

        return

    opponent = (
        "cpu"
        if side == "player"
        else "player"
    )
    opponent = (
        "cpu"
        if side == "player"
        else "player"
    )


    # ------------------------------
    # 毒霧
    # ------------------------------

    if effect == "poison_3":

        state[
            f"{opponent}_poison_turns"
        ] = 3

        state["log"].append(
            (
                "CPU"
                if side == "player"
                else "あなた"
            )
            + "に毒霧が付与された。"
            "残り3ターン。"
        )

        return


    # セレスティアの羽

    if effect == "revive_5":

        state[
            f"{side}_revive"
        ] = True


    # 呪詛

    if (
        effect
        == "discard_random_1"
        and
        state[
            f"{opponent}_hand"
        ]
    ):

        target = random.choice(
            state[
                f"{opponent}_hand"
            ]
        )

        remove_hand_card(
            state,
            opponent,
            target["uid"],
        )

        draw_cards(
            state,
            opponent,
            1,
        )


    # 聖光

    if (
        effect
        == "cleanse_1"
    ):

        state[
            f"{side}_poison_turns"
        ] = 0


# =========================================================
# ノクス
# =========================================================

def apply_nox(
    state,
    side,
    card,
):

    guardian = get_guardian(
        state[
            f"{side}_guardian"
        ]
    )

    if not guardian:
        return

    effect = get_guardian_passive_id(
        guardian
    )

    if (
        effect
        == "dark_draw_20"
        and
        card.get(
            "attribute"
        )
        == "dark"
        and
        random.random()
        < 0.20
    ):

        draw_cards(
            state,
            side,
            1,
        )

        state["log"].append(
            "ノクスの加護で"
            "カードを1枚引いた。"
        )

# =========================================================
# アポカリプス守護神
# =========================================================

def activate_apocalypse_guardian(
    state
):

    effect = random.choices(
        [
            "heal",
            "mp",
            "damage",
            "draw",
            "discard",
        ],
        weights=[
            25,
            20,
            20,
            20,
            15,
        ],
        k=1,
    )[0]


    state["log"].append(
        "アポカリプスの神域効果が発生！"
    )


    if effect == "heal":

        heal(
            state,
            "player",
            2,
        )

        heal(
            state,
            "cpu",
            2,
        )


    elif effect == "mp":

        restore_mp(
            state,
            "player",
            1,
        )

        restore_mp(
            state,
            "cpu",
            1,
        )


    elif effect == "damage":

        apply_damage(
            state,
            "player",
            1,
        )

        apply_damage(
            state,
            "cpu",
            1,
        )


    elif effect == "draw":

        draw_cards(
            state,
            "player",
            1,
        )

        draw_cards(
            state,
            "cpu",
            1,
        )


    elif effect == "discard":

        for side in [
            "player",
            "cpu",
        ]:

            hand = state[
                f"{side}_hand"
            ]

            if hand:

                entry = random.choice(
                    hand
                )

                remove_hand_card(
                    state,
                    side,
                    entry["uid"],
                )

# =========================================================
# 守護神 個人スキル
# =========================================================

def get_available_guardian_personal_skills(
    state,
    side,
    guardian,
):

    available = []

    hp = state[
        f"{side}_hp"
    ]

    last_attribute = state.get(
        f"{side}_last_used_attribute"
    )

    last_card_id = state.get(
        f"{side}_last_used_card_id"
    )

    for skill in guardian.get(
        "personal_skills",
        [],
    ):

        skill_id = skill["id"]

        # イグニス：爆炎連鎖
        if (
            skill_id
            == "flame_chain"
            and
            last_attribute
            != "fire"
        ):
            continue

        # ネレイス：還流
        if (
            skill_id
            == "reflux"
            and
            not last_card_id
        ):
            continue

        # セレスティア：最後の奇跡
        if (
            skill_id
            == "last_miracle"
            and
            hp > 5
        ):
            continue

        # ノクス：死影
        if (
            skill_id
            == "death_shadow"
            and
            last_attribute
            != "dark"
        ):
            continue

        available.append(
            skill
        )

    return available


def activate_guardian_personal_skill(
    state,
    side,
    guardian,
    skill,
):

    opponent = (
        "cpu"
        if side == "player"
        else "player"
    )

    actor_name = (
        "あなた"
        if side == "player"
        else "CPU"
    )

    skill_id = skill["id"]

    state["guardian_skill_event_id"] += 1

    state["guardian_skill_event"] = {
        "id": state["guardian_skill_event_id"],
        "side": side,
        "guardian_id": guardian["id"],
        "guardian_name": guardian["name"],
        "attribute": guardian.get(
            "attribute",
            "neutral",
        ),
        "skill_id": skill["id"],
        "skill_name": skill["name"],
    }

    state["log"].append(
        f"{guardian['name']}の個人スキル"
        f"「{skill['name']}」が発動！"
    )

        # =====================================================
    # 炎帝イグニス
    # =====================================================

    # 灼熱
    if skill_id == "scorch":

        apply_damage(
            state,
            opponent,
            2,
        )

        state["log"].append(
            (
                "CPU"
                if side == "player"
                else "あなた"
            )
            + "は灼熱により2ダメージ！"
        )

        check_defeat(
            state,
            opponent,
        )

        return


    # 業火
    if skill_id == "inferno":

        state[
            f"{side}_next_attack_bonus"
        ] = 3

        state["log"].append(
            f"{actor_name}の次の攻撃ダメージが"
            "3上昇する！"
        )

        return


    # 爆炎連鎖
    if skill_id == "flame_chain":

        apply_damage(
            state,
            opponent,
            3,
        )

        state["log"].append(
            (
                "CPU"
                if side == "player"
                else "あなた"
            )
            + "は爆炎連鎖により3ダメージ！"
        )

        check_defeat(
            state,
            opponent,
        )

        return

            # =====================================================
    # 深海神ネレイス
    # =====================================================

    # 潮の恵み
    if skill_id == "tide_blessing":

        restore_mp(
            state,
            side,
            2,
        )

        state["log"].append(
            f"{actor_name}は潮の恵みでMP2回復。"
        )

        return


    # 魔力浸食
    if skill_id == "mana_erosion":

        mp_key = f"{opponent}_mp"

        before = state[mp_key]

        state[mp_key] = max(
            0,
            state[mp_key] - 2,
        )

        reduced = before - state[mp_key]

        state["log"].append(
            (
                "CPU"
                if side == "player"
                else "あなた"
            )
            + f"のMPが{reduced}減少した。"
        )

        return


    # 還流
    if skill_id == "reflux":

        card_id = state.get(
            f"{side}_last_used_card_id"
        )

        if not card_id:
            return

        hand = state[
            f"{side}_hand"
        ]

        if len(hand) >= MAX_HAND:

            state["log"].append(
                "還流が発動したが、"
                "手札が上限のためカードを戻せなかった。"
            )

            return

        # 捨て札から対象カードを1枚だけ取り除く
        if card_id in state["discard"]:

            state["discard"].remove(
                card_id
            )

            hand.append(
                _hand_card(
                    card_id
                )
            )

            card = get_card(
                card_id
            )

            card_name = (
                card["name"]
                if card
                else card_id
            )

            state["log"].append(
                f"還流により"
                f"「{card_name}」が手札へ戻った！"
            )

        return

            # =====================================================
    # 森羅神ユグドラ
    # =====================================================

    # 世界樹の雫
    if skill_id == "world_tree_drop":

        recovered = heal(
            state,
            side,
            3,
        )

        state["log"].append(
            f"{actor_name}は世界樹の雫で"
            f"HP{recovered}回復。"
        )

        return


    # 再生
    if skill_id == "regeneration":

        state[
            f"{side}_regeneration_turns"
        ] = 3

        state["log"].append(
            f"{actor_name}に再生効果が付与された。"
            "3ターンの間、ターン開始時にHP1回復する。"
        )

        return


    # 浄化の葉
    if skill_id == "purification_leaf":

        cleansed = False

        # 毒を優先して解除
        if (
            state[
                f"{side}_poison_turns"
            ]
            > 0
        ):

            state[
                f"{side}_poison_turns"
            ] = 0

            cleansed = True

        # 攻撃低下を解除
        elif (
            state[
                f"{side}_attack_down"
            ]
            > 0
        ):

            state[
                f"{side}_attack_down"
            ] = 0

            cleansed = True

        if cleansed:

            state["log"].append(
                f"{actor_name}の状態異常が"
                "浄化の葉によって解除された。"
            )

        else:

            state["log"].append(
                "浄化の葉が発動したが、"
                "解除できる状態異常はなかった。"
            )

        return

            # =====================================================
    # 岩王ガルド
    # =====================================================

    # 岩壁
    if skill_id == "stone_wall":

        state[
            f"{side}_next_damage_reduction"
        ] = 3

        state["log"].append(
            f"{actor_name}に岩壁が展開された。"
            "次に受けるダメージを3軽減する。"
        )

        return


    # 鉄壁
    if skill_id == "iron_wall":

        state[
            f"{side}_iron_wall"
        ] = True

        state["log"].append(
            f"{actor_name}は鉄壁状態になった。"
            "次に受けるダメージを半減する。"
        )

        return


    # 岩砕反撃
    if skill_id == "stone_counter":

        state[
            f"{side}_counter_damage"
        ] = 2

        state["log"].append(
            f"{actor_name}は岩砕反撃を構えた。"
            "次に攻撃を受けた時、相手に2ダメージを返す。"
        )

        return

            # =====================================================
    # セレスティア
    # =====================================================

    # 聖光
    if skill_id == "holy_light":

        heal_amount = (
            5
            if state[f"{side}_hp"] <= 10
            else 3
        )

        recovered = heal(
            state,
            side,
            heal_amount,
        )

        state["log"].append(
            f"{actor_name}は聖光で"
            f"HP{recovered}回復。"
        )

        return


    # 天護
    if skill_id == "divine_protection":

        state[
            f"{side}_next_damage_nullify"
        ] = True

        state["log"].append(
            f"{actor_name}は天護を受けた。"
            "次に受けるダメージを1回無効化する。"
        )

        return


    # 最後の奇跡
    if skill_id == "last_miracle":

        hp_key = f"{side}_hp"

        if state[hp_key] < 5:
            state[hp_key] = 5

        restore_mp(
            state,
            side,
            2,
        )

        state["log"].append(
            f"{actor_name}に最後の奇跡が発動！"
            "HPを5まで回復し、MP2回復。"
        )

        return

            # =====================================================
    # 冥神ノクス
    # =====================================================

    # 冥府の導き
    if skill_id == "underworld_guidance":

        drawn = draw_cards(
            state,
            side,
            1,
        )

        state["log"].append(
            f"{actor_name}は冥府の導きで"
            f"カードを{drawn}枚引いた。"
        )

        return


    # 黒蝕
    if skill_id == "black_eclipse":

        opponent_hand = state[
            f"{opponent}_hand"
        ]

        if not opponent_hand:

            state["log"].append(
                "黒蝕が発動したが、"
                "対象の手札がなかった。"
            )

            return

        target = random.choice(
            opponent_hand
        )

        state[
            f"{opponent}_blocked_card_uid"
        ] = target["uid"]

        state[
            f"{opponent}_blocked_card_turns"
        ] = 2

        target_card = get_card(
            target["card_id"]
        )

        target_name = (
            target_card["name"]
            if target_card
            else target["card_id"]
        )

        state["log"].append(
            f"黒蝕により"
            f"「{target_name}」が次のターン使用不能になった！"
        )

        return


    # 死影
    if skill_id == "death_shadow":

        apply_damage(
            state,
            opponent,
            3,
        )

        state["log"].append(
            (
                "CPU"
                if side == "player"
                else "あなた"
            )
            + "は死影により3ダメージ！"
        )

        check_defeat(
            state,
            opponent,
        )

        return

            # =====================================================
    # アポカリプス
    # =====================================================

    # 終末の鐘
    if skill_id == "bell_of_end":

        damage = random.randint(
            1,
            5,
        )

        apply_damage(
            state,
            opponent,
            damage,
        )

        state["log"].append(
            (
                "CPU"
                if side == "player"
                else "あなた"
            )
            + f"は終末の鐘により"
            f"{damage}ダメージ！"
        )

        check_defeat(
            state,
            opponent,
        )

        return


    # 世界改変
    if skill_id == "world_rewrite":

        state["log"].append(
            "世界改変により神域が塗り替えられた！"
        )

        activate_apocalypse_guardian(
            state
        )

        return


    # 黙示録
    if skill_id == "revelation":

        effect = random.choice(
            [
                "self_heal",
                "enemy_damage",
                "self_mp",
                "enemy_mp",
                "draw",
            ]
        )

        if effect == "self_heal":

            recovered = heal(
                state,
                side,
                5,
            )

            state["log"].append(
                f"{actor_name}は黙示録により"
                f"HP{recovered}回復。"
            )


        elif effect == "enemy_damage":

            apply_damage(
                state,
                opponent,
                5,
            )

            state["log"].append(
                (
                    "CPU"
                    if side == "player"
                    else "あなた"
                )
                + "は黙示録により5ダメージ！"
            )

            check_defeat(
                state,
                opponent,
            )


        elif effect == "self_mp":

            restore_mp(
                state,
                side,
                3,
            )

            state["log"].append(
                f"{actor_name}は黙示録により"
                "MP3回復。"
            )


        elif effect == "enemy_mp":

            mp_key = f"{opponent}_mp"

            before = state[mp_key]

            state[mp_key] = max(
                0,
                state[mp_key] - 3,
            )

            reduced = (
                before
                - state[mp_key]
            )

            state["log"].append(
                (
                    "CPU"
                    if side == "player"
                    else "あなた"
                )
                + f"のMPが黙示録により"
                f"{reduced}減少した。"
            )


        elif effect == "draw":

            drawn = draw_cards(
                state,
                side,
                2,
            )

            state["log"].append(
                f"{actor_name}は黙示録により"
                f"カードを{drawn}枚引いた。"
            )

        return


def try_activate_guardian_personal_skill(
    state,
    side,
):

    guardian = get_guardian(
        state.get(
            f"{side}_guardian"
        )
    )

    if not guardian:
        return False

    skills = guardian.get(
        "personal_skills",
        [],
    )

    if not skills:
        return False

    rate = guardian.get(
        "personal_skill_rate",
        0.25,
    )

    if random.random() >= rate:
        return False

    available_skills = (
        get_available_guardian_personal_skills(
            state,
            side,
            guardian,
        )
    )

    if not available_skills:
        return False

    skill = random.choice(
        available_skills
    )

    activate_guardian_personal_skill(
        state,
        side,
        guardian,
        skill,
    )

    return True
# =========================================================
# 行動終了
# =========================================================

def finish_action(
    state,
    side,
):

    if state["winner"]:
        return

    # 守護神 個人スキル判定
    try_activate_guardian_personal_skill(
        state,
        side,
    )

    if state["winner"]:
        return

    if state["turn_number"] >= get_turn_limit(state):
        finish_by_turn_limit(state)
        return

    next_side = get_next_battle_side(
        state,
        side,
    )

    if not next_side:
        return

    state["next_side"] = next_side
    state["phase"] = "turn_result"
# =========================================================
# 祈る
# =========================================================

def pray(
    state,
    side,
):

    expected = (
        "player_turn"
        if side == "player"
        else "cpu_turn"
    )


    if (
        state["phase"]
        != expected
    ):

        return False


    hand = state[f"{side}_hand"]

    if len(hand) >= MAX_HAND:
        discardable = [
            entry for entry in hand
            if entry["card_id"] != "guardian_relic"
        ]

        if not discardable:
            state["log"].append(
                f"{get_side_name(side)}は交換可能なカードがないため"
                "ターンを終了した。"
            )
            finish_action(state, side)
            return True

        entry = random.choice(discardable)
        card = get_card(entry["card_id"])

        remove_hand_card(state, side, entry["uid"])

        card_name = card["name"] if card else entry["card_id"]

        state["log"].append(
            f"{get_side_name(side)}は手札上限のため"
            f"「{card_name}」を破棄した。"
        )


    draw_cards(
        state,
        side,
        1,
    )


    state["log"].append(
        (
            "あなた"
            if side == "player"
            else "CPU"
        )
        + "は祈り、カードを1枚引いた。"
    )


        # ------------------------------
    # 回帰の時計
    # 「祈る」を選んだ場合、
    # 直前の自分のターンはカード使用ではないため
    # 回収対象をリセットする
    # ------------------------------

    state[
        f"{side}_reincarnation_source_card_id"
    ] = None

    finish_action(
        state,
        side,
    )

    return True


# =========================================================
# CPU
# =========================================================

def run_cpu_turn(state):
    if (
        state["phase"] != "cpu_turn"
        or state["winner"]
    ):
        return

    side = state.get(
        "turn_side",
        "cpu",
    )

    # CPU以外のsideなら処理しない
    if side not in get_cpu_sides(state):
        return

    # 倒されているCPUは行動しない
    if state.get(
        f"{side}_hp",
        0,
    ) <= 0:
        finish_action(
            state,
            side,
        )
        return

    usable = []

    blocked_uid = state.get(
        f"{side}_blocked_card_uid"
    )

    for entry in state[
        f"{side}_hand"
    ]:
        card = get_card(
            entry["card_id"]
        )

        if not card:
            continue

        # 黒蝕対象カードは使用不能
        if (
            blocked_uid
            and entry["uid"] == blocked_uid
        ):
            continue

        if card_can_be_used(
            state,
            side,
            card,
        ):
            usable.append(
                (
                    entry,
                    card,
                )
            )

    # ------------------------------
    # 回復優先
    # ------------------------------

    if state[
        f"{side}_hp"
    ] <= 18:
        healing = [
            pair
            for pair in usable
            if pair[1].get("heal")
        ]

        if healing:
            entry, card = max(
                healing,
                key=lambda pair:
                    pair[1].get(
                        "heal",
                        0,
                    ),
            )

            play_card(
                state,
                side,
                entry["uid"],
            )
            return

    # ------------------------------
    # 攻撃優先
    # ------------------------------

    attacks = [
        pair
        for pair in usable
        if pair[1].get("attack")
    ]

    if attacks:
        entry, card = max(
            attacks,
            key=lambda pair:
                pair[1].get(
                    "attack",
                    0,
                ),
        )

        # 自分以外の生存者から攻撃対象を取得
        target_sides = (
            get_attack_target_sides(
                state,
                side,
            )
        )

        # 攻撃可能な相手がいない
        if not target_sides:
            finish_action(
                state,
                side,
            )
            return

        # CPUは生存している敵からランダム選択
        target_id = random.choice(
            target_sides
        )

        play_card(
            state,
            side,
            entry["uid"],
            target_id=target_id,
        )
        return

    # ------------------------------
    # その他のカード
    # ------------------------------

    if usable:
        entry, card = random.choice(
            usable
        )

        play_card(
            state,
            side,
            entry["uid"],
        )
        return

    # ------------------------------
    # 何もできない
    # ------------------------------

    if not pray(
        state,
        side,
    ):
        finish_action(
            state,
            side,
        )
# =========================================================
# ターン制限
# =========================================================

def finish_by_turn_limit(state):
    sides = ("player", *get_cpu_sides(state))

    alive = [
        side for side in sides
        if state.get(f"{side}_hp", 0) > 0
    ]

    highest_hp = max(
        (state[f"{side}_hp"] for side in alive),
        default=0,
    )

    leaders = [
        side for side in alive
        if state[f"{side}_hp"] == highest_hp
    ]

    if len(leaders) != 1:
        state["winner"] = "draw"
        message = "残存HPが同率のため引き分け。"
    else:
        winner = leaders[0]
        state["winner"] = (
            "player" if winner == "player" else "cpu"
        )
        message = f"{get_side_name(winner)}の判定勝利。"

    state["phase"] = "finished"
    state["pending_attack"] = None
    state.pop("next_side", None)

    state["log"].append(
        f"{MAX_TURNS}ターン終了。{message}"
    )


def public_state(state):

    player_guardian = (
        get_guardian(
            state["player_guardian"]
        )
        if state["player_guardian"]
        else None
    )

    cpu_guardian = (
        get_guardian(
            state["cpu_guardian"]
        )
        if state["cpu_guardian"]
        else None
    )

    hand = serialize_hand(
        state["player_hand"]
    )

    pending_attack = state.get(
        "pending_attack"
    )

    attack_attribute = (
        pending_attack.get(
            "attribute",
            "neutral",
        )
        if pending_attack
        else "neutral"
    )


    for card in hand:

        card[
            "blocked_by_black_eclipse"
        ] = (
            card["uid"]
            == state.get(
                "player_blocked_card_uid"
            )
        )

        card["usable"] = (
            state["phase"]
            == "player_turn"
            and
            card_can_be_used(
                state,
                "player",
                card,
            )
            and
            not card[
                "blocked_by_black_eclipse"
            ]
        )

        card["defendable"] = (
            state["phase"]
            == "player_defense"
            and
            card["type"]
            == "defense"
            and
            defense_card_matches_attack(
                card,
                attack_attribute,
            )
            and
            state["player_mp"]
            >= card.get(
                "mp_cost",
                0,
            )
        )


    return {
        "npc_count":
            len(
                get_cpu_sides(state)
            ),
        "last_action":
            state.get(
                "last_action"
            ),

        "player_hp":
            state["player_hp"],

        "player_mp":
            state["player_mp"],

        "player_status_effects": {
            "poison_turns":
                state.get(
                    "player_poison_turns",
                    0,
                ),

            "attack_down":
                state.get(
                    "player_attack_down",
                    0,
                ),

            "regeneration_turns":
                state.get(
                    "player_regeneration_turns",
                    0,
                ),

            "damage_reduction":
                state.get(
                    "player_next_damage_reduction",
                    0,
                ),

            "iron_wall":
                state.get(
                    "player_iron_wall",
                    False,
                ),

            "damage_nullify":
                state.get(
                    "player_next_damage_nullify",
                    False,
                ),

            "counter_damage":
                state.get(
                    "player_counter_damage",
                    0,
                ),

            "black_eclipse":
                state.get(
                    "player_blocked_card_turns",
                    0,
                ),
        },

        "cpu_hp":
            state["cpu_hp"],

        "cpu_mp":
            state["cpu_mp"],

        "cpu_status_effects": {
            "poison_turns":
                state.get(
                    "cpu_poison_turns",
                    0,
                ),

            "attack_down":
                state.get(
                    "cpu_attack_down",
                    0,
                ),

            "regeneration_turns":
                state.get(
                    "cpu_regeneration_turns",
                    0,
                ),

            "damage_reduction":
                state.get(
                    "cpu_next_damage_reduction",
                    0,
                ),

            "iron_wall":
                state.get(
                    "cpu_iron_wall",
                    False,
                ),

            "damage_nullify":
                state.get(
                    "cpu_next_damage_nullify",
                    False,
                ),

            "counter_damage":
                state.get(
                    "cpu_counter_damage",
                    0,
                ),

            "black_eclipse":
                state.get(
                    "cpu_blocked_card_turns",
                    0,
                ),
        },

                "opponents": [
            {
                "id":
                    cpu_side,

                "name":
                    get_side_name(
                        cpu_side
                    ),

                "hp":
                    state.get(
                        f"{cpu_side}_hp",
                        0,
                    ),

                "mp":
                    state.get(
                        f"{cpu_side}_mp",
                        0,
                    ),

                "hand_count":
                    len(
                        state.get(
                            f"{cpu_side}_hand",
                            [],
                        )
                    ),

                    "guardian":
    (
        get_guardian(
            state.get(
                f"{cpu_side}_guardian"
            )
        )
        if state.get(
            f"{cpu_side}_guardian"
        )
        else None
    ),

"status_effects": {
    "poison_turns":
        state.get(
            f"{cpu_side}_poison_turns",
            0,
        ),

    "attack_down":
        state.get(
            f"{cpu_side}_attack_down",
            0,
        ),

    "regeneration_turns":
        state.get(
            f"{cpu_side}_regeneration_turns",
            0,
        ),

    "damage_reduction":
        state.get(
            f"{cpu_side}_next_damage_reduction",
            0,
        ),

    "iron_wall":
        state.get(
            f"{cpu_side}_iron_wall",
            False,
        ),

    "damage_nullify":
        state.get(
            f"{cpu_side}_next_damage_nullify",
            False,
        ),

    "counter_damage":
        state.get(
            f"{cpu_side}_counter_damage",
            0,
        ),

    "black_eclipse":
        state.get(
            f"{cpu_side}_blocked_card_turns",
            0,
        ),
},

                "alive":
                    state.get(
                        f"{cpu_side}_hp",
                        0,
                    )
                    > 0,
            }

            for cpu_side
            in get_cpu_sides(state)
        ],
        "hand":
            hand,

        "player_hand_count":
            len(
                state[
                    "player_hand"
                ]
            ),

        "cpu_hand_count":
            len(
                state[
                    "cpu_hand"
                ]
            ),

        "phase":
            state["phase"],

        "winner":
            state["winner"],

        "turn_number":
            state[
                "turn_number"
            ],

        "pending_attack":
            state[
                "pending_attack"
            ],

        "player_guardian":
            player_guardian,

        "cpu_guardian":
            cpu_guardian,

        "guardian_skill_event":
            state.get(
                "guardian_skill_event"
            ),

        "log":
            state["log"][-12:],
    }


    # =========================================================
# 戦闘進行
# =========================================================

def advance_battle(state):

    if state["winner"]:
        return False

    phase = state["phase"]

    # CPUの行動開始
    if phase == "cpu_turn":

        state["last_action"] = None

        run_cpu_turn(state)

        return True

        # プレイヤーの攻撃演出終了
    if phase == "player_action":

        attack = state.get(
            "pending_attack"
        )

        if not attack:
            return False

        defender = attack.get(
            "defender"
        )

        # ------------------------------
        # 自分自身への攻撃
        # 防御フェーズを挟まず直接解決
        # ------------------------------
        if defender == "player":

            state["log"].append(
                f"あなたは自分自身に"
                f"{attack['damage']}の攻撃！"
            )

            resolve_defense(
                state,
                "player",
                [],
            )

            return True

        # ------------------------------
        # CPUへの通常攻撃
        # ------------------------------
        state["phase"] = "cpu_defense"

        return True
    # CPUの防御処理
    if phase == "cpu_defense":

        cpu_defend(state)

        return True

            # CPUの攻撃演出終了
    if phase == "cpu_action":

        attack = state[
            "pending_attack"
        ]

        if not attack:
            return False

        defender = attack[
            "defender"
        ]

        if defender == "player":

            state["phase"] = (
                "player_defense"
            )

        else:

            state["phase"] = (
                "cpu_defense"
            )

        attacker_name = (
            get_side_name(
                attack["attacker"]
            )
        )

        state["log"].append(
            f"{attacker_name}から"
            f"{attack['damage']}の攻撃！"
        )

        return True

    # 行動結果の表示終了
    if phase == "turn_result":

        side = state.pop(
            "next_side",
            None,
        )

        valid_sides = [
            "player",
            *get_cpu_sides(state),
        ]

        if side not in valid_sides:
            return False

        state["last_action"] = None

        state["phase"] = (
            "player_turn"
            if side == "player"
            else "cpu_turn"
        )

        begin_turn(
            state,
            side,
        )

        return True

    return False