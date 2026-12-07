import random
from uuid import uuid4

from .cards import (
    build_deck,
    get_card,
)

from .guardians import (
    GUARDIAN_MASTER,
)


MAX_HP = 40
BASE_MP = 10
MAX_HAND = 10
INITIAL_HAND = 7
MAX_TURNS = 30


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


def get_guardian(guardian_id):

    for guardian in GUARDIAN_MASTER:

        if guardian["id"] == guardian_id:
            return guardian

    return None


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

    hand_key = f"{side}_hand"

    hand = state[hand_key]

    drawn = 0

    while (
        drawn < count
        and len(hand) < MAX_HAND
    ):

        if not state["deck"]:

            if not state["discard"]:
                break

            state["deck"] = (
                state["discard"]
            )

            state["discard"] = []

            random.shuffle(
                state["deck"]
            )

        card_id = (
            state["deck"].pop()
        )

        hand.append(
            _hand_card(card_id)
        )

        drawn += 1

    return drawn


# =========================================================
# 新規ゲーム
# =========================================================

def create_game():

    deck = [
        card["id"]
        for card in build_deck()
    ]

    random.shuffle(deck)

    state = {
        "player_hp": MAX_HP,
        "player_mp": BASE_MP,

        "cpu_hp": MAX_HP,
        "cpu_mp": BASE_MP,

        "player_hand": [],
        "cpu_hand": [],

        "deck": deck,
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

        "player_poison_turns": 0,
        "cpu_poison_turns": 0,

        "log": [
            "神域戦が開始されました。",
            "両者とも守護神を持たずに戦闘開始。",
        ],
    }

    draw_cards(
        state,
        "player",
        INITIAL_HAND,
    )

    draw_cards(
        state,
        "cpu",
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


    if (
        guardian["effect"]
        == "starting_mp_plus_3"
    ):

        state[
            f"{side}_mp"
        ] += 3


    if (
        guardian["effect"]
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


    state["turn_number"] += 1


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

        effect = guardian["effect"]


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


    if (
        guardian["effect"]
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


    # 回帰の時計はv2
    if (
        card.get("effect")
        == "recover_discard"
    ):

        return False


    return True


# =========================================================
# カード使用
# =========================================================

def play_card(
    state,
    side,
    uid,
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


    mp_cost = card.get(
        "mp_cost",
        0,
    )


    state[
        f"{side}_mp"
    ] -= mp_cost


    remove_hand_card(
        state,
        side,
        uid,
    )


    actor_name = (
        "あなた"
        if side == "player"
        else "CPU"
    )

    state["log"].append(
        f"{actor_name}は"
        f"「{card['name']}」を使用。"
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

    if card.get(
        "attack"
    ):

        create_attack(
            state,
            side,
            card,
        )

        return True
    # ------------------------------
    # 回復
    # ------------------------------

    if card.get(
        "heal"
    ):

        recovered = heal(
            state,
            side,
            card["heal"],
        )

        state["log"].append(
            f"{actor_name}は"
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
            state[f"{side}_hp"] -= amount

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
):

    defender = (
        "cpu"
        if side == "player"
        else "player"
    )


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


    state[
        "pending_attack"
    ] = {
        "attacker":
            side,

        "defender":
            defender,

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


    if defender == "player":

        state["phase"] = "cpu_action"

    else:

        state["phase"] = "player_action"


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

    attack = (
        state[
            "pending_attack"
        ]
    )


    cpu_hand = state[
        "cpu_hand"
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
            state["cpu_mp"]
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
                >= attack[
                    "damage"
                ]
            ):
                break


    resolve_defense(
        state,
        "cpu",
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
        (
            "あなた"
            if defender == "player"
            else "CPU"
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


    if (
        damage > 0
        and
        attack_effect
        == "poison_3"
    ):

        state[
            f"{defender}_poison_turns"
        ] = 3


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


    state[
        f"{side}_hp"
    ] -= damage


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


    used_key = (
        f"{side}_low_hp_guardian_used"
    )


    if (
        guardian["effect"]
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


    state["winner"] = (
        "cpu"
        if side == "player"
        else "player"
    )


    state["phase"] = "finished"


# =========================================================
# 非攻撃特殊効果
# =========================================================

def resolve_non_attack_effect(
    state,
    side,
    card,
):

    effect = card.get(
        "effect"
    )

        # ------------------------------
    # 神託の祭具
    # ------------------------------

    if (
        effect
        == "summon_random_guardian"
    ):

        summon_random_guardian(
            state,
            side,
        )


    opponent = (
        "cpu"
        if side == "player"
        else "player"
    )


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


    if (
        guardian["effect"]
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
# 行動終了
# =========================================================

def finish_action(state, side):

    if state["winner"]:
        return

    state["next_side"] = (
        "cpu"
        if side == "player"
        else "player"
    )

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


    if (
        len(
            state[
                f"{side}_hand"
            ]
        )
        >= MAX_HAND
    ):

        return False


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


    finish_action(
        state,
        side,
    )

    return True


# =========================================================
# CPU
# =========================================================

def run_cpu_turn(
    state
):

    if (
        state["phase"]
        != "cpu_turn"
        or
        state["winner"]
    ):

        return


    usable = []


    for entry in state[
        "cpu_hand"
    ]:

        card = get_card(
            entry[
                "card_id"
            ]
        )

        if (
            card
            and
            card_can_be_used(
                state,
                "cpu",
                card,
            )
        ):

            usable.append(
                (
                    entry,
                    card,
                )
            )


    # 回復優先

    if state["cpu_hp"] <= 18:

        healing = [
            pair
            for pair in usable
            if pair[1].get(
                "heal"
            )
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
                "cpu",
                entry["uid"],
            )

            return


    # 攻撃優先

    attacks = [
        pair
        for pair in usable
        if pair[1].get(
            "attack"
        )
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

        play_card(
            state,
            "cpu",
            entry["uid"],
        )

        return


    # その他

    if usable:

        entry, card = (
            random.choice(
                usable
            )
        )

        play_card(
            state,
            "cpu",
            entry["uid"],
        )

        return


    # 何もできない

    if not pray(
        state,
        "cpu",
    ):

        finish_action(
            state,
            "cpu",
        )


# =========================================================
# ターン制限
# =========================================================

def finish_by_turn_limit(
    state
):

    player_hp = (
        state["player_hp"]
    )

    cpu_hp = (
        state["cpu_hp"]
    )


    if player_hp > cpu_hp:

        state["winner"] = (
            "player"
        )

    elif cpu_hp > player_hp:

        state["winner"] = (
            "cpu"
        )

    elif (
        state["player_mp"]
        > state["cpu_mp"]
    ):

        state["winner"] = (
            "player"
        )

    elif (
        state["cpu_mp"]
        > state["player_mp"]
    ):

        state["winner"] = (
            "cpu"
        )

    else:

        state["winner"] = (
            "draw"
        )


    state["phase"] = "finished"


# =========================================================
# JSON用
# =========================================================

def public_state(state):

    player_guardian = (
        get_guardian(
            state[
                "player_guardian"
            ]
        )
        if state[
            "player_guardian"
        ]
        else None
    )


    cpu_guardian = (
        get_guardian(
            state[
                "cpu_guardian"
            ]
        )
        if state[
            "cpu_guardian"
        ]
        else None
    )


    hand = serialize_hand(
        state["player_hand"]
    )


    for card in hand:

        card["usable"] = (
            state["phase"]
            == "player_turn"
            and
            card_can_be_used(
                state,
                "player",
                card,
            )
        )

        card["defendable"] = (
            state["phase"]
            == "player_defense"
            and
            card["type"]
            == "defense"
            and
            state[
                "player_mp"
            ]
            >= card.get(
                "mp_cost",
                0,
            )
        )


    return {
        "last_action":
            state.get("last_action"),

        "player_hp":
            state["player_hp"],

        "player_mp":
            state["player_mp"],

        "cpu_hp":
            state["cpu_hp"],

        "cpu_mp":
            state["cpu_mp"],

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

        "deck_count":
            len(
                state[
                    "deck"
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

        state["phase"] = "cpu_defense"

        return True

    # CPUの防御処理
    if phase == "cpu_defense":

        cpu_defend(state)

        return True

    # CPUの攻撃演出終了
    if phase == "cpu_action":

        attack = state["pending_attack"]

        if not attack:
            return False

        state["phase"] = "player_defense"

        state["log"].append(
            f"CPUから{attack['damage']}の攻撃！"
        )

        return True

    # 行動結果の表示終了
    if phase == "turn_result":

        side = state.pop("next_side", None)

        if side not in ("player", "cpu"):
            return False

        state["last_action"] = None

        state["phase"] = (
            "player_turn"
            if side == "player"
            else "cpu_turn"
        )

        begin_turn(state, side)

        return True

    return False