GUARDIAN_MASTER = [
    {
        "id": "ignis",
        "name": "炎帝イグニス",
        "attribute": "fire",
        "description": "火属性攻撃を強化し、攻撃的な固有能力を発動する。",
        "passive": {
            "id": "fire_attack_plus_1",
            "name": "炎帝の加護",
            "description": "火属性攻撃のダメージ+1。",
        },
        "personal_skill_rate": 0.25,
        "personal_skills": [
            {
                "id": "scorch",
                "name": "灼熱",
                "description": "敵に2ダメージ。",
            },
            {
                "id": "inferno",
                "name": "業火",
                "description": "次に使用する攻撃カードのダメージ+3。",
            },
            {
                "id": "flame_chain",
                "name": "爆炎連鎖",
                "description": "直前に火属性カードを使用していた場合、敵に追加3ダメージ。",
            },
        ],
    },
    {
        "id": "nereis",
        "name": "深海神ネレイス",
        "attribute": "water",
        "description": "MPとカード資源を操る守護神。",
        "passive": {
            "id": "starting_mp_plus_3",
            "name": "深海の恩恵",
            "description": "対戦開始時MP+3。",
        },
        "personal_skill_rate": 0.25,
        "personal_skills": [
            {
                "id": "tide_blessing",
                "name": "潮の恵み",
                "description": "MPを2回復。",
            },
            {
                "id": "mana_erosion",
                "name": "魔力浸食",
                "description": "敵のMPを2減少。",
            },
            {
                "id": "reflux",
                "name": "還流",
                "description": "最後に使用したカードを手札へ戻す。",
            },
        ],
    },
    {
        "id": "yggdra",
        "name": "森羅神ユグドラ",
        "attribute": "grass",
        "description": "回復と持久戦を得意とする守護神。",
        "passive": {
            "id": "heal_every_5_turns",
            "name": "生命循環",
            "description": "5ターンごとにHP2回復。",
        },
        "personal_skill_rate": 0.25,
        "personal_skills": [
            {
                "id": "world_tree_drop",
                "name": "世界樹の雫",
                "description": "HPを3回復。",
            },
            {
                "id": "regeneration",
                "name": "再生",
                "description": "3ターンの間、ターン開始時にHP1回復。",
            },
            {
                "id": "purification_leaf",
                "name": "浄化の葉",
                "description": "自分の状態異常またはデバフを1つ解除。",
            },
        ],
    },
    {
        "id": "gald",
        "name": "岩王ガルド",
        "attribute": "rock",
        "description": "防御と反撃を得意とする守護神。",
        "passive": {
            "id": "first_damage_minus_4",
            "name": "不動の岩壁",
            "description": "最初に受けるダメージを4軽減。",
        },
        "personal_skill_rate": 0.25,
        "personal_skills": [
            {
                "id": "stone_wall",
                "name": "岩壁",
                "description": "次に受けるダメージを3軽減。",
            },
            {
                "id": "iron_wall",
                "name": "鉄壁",
                "description": "そのターンに受けるダメージを半減。",
            },
            {
                "id": "stone_counter",
                "name": "岩砕反撃",
                "description": "次に攻撃を受けた時、相手へ2ダメージ。",
            },
        ],
    },
    {
        "id": "celestia",
        "name": "セレスティア",
        "attribute": "light",
        "description": "瀕死状態からの逆転を得意とする守護神。",
        "passive": {
            "id": "low_hp_heal_4",
            "name": "天命",
            "description": "初めてHP10以下になった時HP4回復。",
        },
        "personal_skill_rate": 0.25,
        "personal_skills": [
            {
                "id": "holy_light",
                "name": "聖光",
                "description": "HPを3回復。HP10以下なら5回復。",
            },
            {
                "id": "divine_protection",
                "name": "天護",
                "description": "次に受けるダメージを1回無効化。",
            },
            {
                "id": "last_miracle",
                "name": "最後の奇跡",
                "description": "HP5以下の時、HPを5まで回復しMP+2。",
            },
        ],
    },
    {
        "id": "nox",
        "name": "冥神ノクス",
        "attribute": "dark",
        "description": "闇属性と手札妨害を得意とする守護神。",
        "passive": {
            "id": "dark_draw_20",
            "name": "冥界の誘い",
            "description": "闇属性カード使用時20%で1枚追加ドロー。",
        },
        "personal_skill_rate": 0.25,
        "personal_skills": [
            {
                "id": "underworld_guidance",
                "name": "冥府の導き",
                "description": "カードを1枚ドロー。",
            },
            {
                "id": "black_eclipse",
                "name": "黒蝕",
                "description": "敵の手札1枚を次のターン使用不能にする。",
            },
            {
                "id": "death_shadow",
                "name": "死影",
                "description": "直前に闇属性カードを使用していた場合、敵に3ダメージ。",
            },
        ],
    },
    {
        "id": "apocalypse",
        "name": "アポカリプス",
        "attribute": "neutral",
        "description": "神域そのものを変化させる終末の守護神。",
        "passive": {
            "id": "chaos_every_3_turns",
            "name": "終末律",
            "description": "3ターンごとに神域効果が発生する。",
        },
        "personal_skill_rate": 0.25,
        "personal_skills": [
            {
                "id": "bell_of_end",
                "name": "終末の鐘",
                "description": "敵に1～5のランダムダメージ。",
            },
            {
                "id": "world_rewrite",
                "name": "世界改変",
                "description": "現在の神域効果を別のものへ変更する。",
            },
            {
                "id": "revelation",
                "name": "黙示録",
                "description": "複数の強力な効果からランダムで1つ発動する。",
            },
        ],
    },
]