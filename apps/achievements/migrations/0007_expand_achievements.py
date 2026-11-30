from django.db import migrations


# code, title, category, rank, condition, target
ACHIEVEMENTS = [

    # 回帰・成長：5種類
    ("level_10", "旅立ちの証", "growth", "F", "level", 10),
    ("level_50", "成長の軌跡", "growth", "F", "level", 50),
    ("reincarnation_5", "輪廻の歩み", "growth", "F", "reincarnation", 5),
    ("reincarnation_200", "時を超える者", "growth", "A", "reincarnation", 200),
    ("reincarnation_2000", "無限の輪廻", "growth", "S", "reincarnation", 2000),

    # 探索・戦闘：9種類
    ("explore_10", "好奇心の芽生え", "exploration", "F", "exploration_count", 10),
    ("explore_50", "冒険の足跡", "exploration", "F", "exploration_count", 50),
    ("explore_250", "放浪者", "exploration", "E", "exploration_count", 250),
    ("explore_500", "歴戦の旅人", "exploration", "D", "exploration_count", 500),
    ("explore_2500", "未踏の開拓者", "exploration", "C", "exploration_count", 2500),
    ("explore_5000", "世界を巡る者", "exploration", "B", "exploration_count", 5000),
    ("explore_25000", "果てなき旅路", "exploration", "S", "exploration_count", 25000),
    ("explore_50000", "世界の探究者", "exploration", "S", "exploration_count", 50000),
    ("explore_100000", "世界の観測者", "exploration", "S", "exploration_count", 100000),

    # 闘技場：8種類
    ("arena_win_10", "新進気鋭", "arena", "F", "arena_wins", 10),
    ("arena_win_50", "闘技場の常連", "arena", "E", "arena_wins", 50),
    ("arena_win_250", "不屈の戦士", "arena", "B", "arena_wins", 250),
    ("arena_win_500", "百戦錬磨", "arena", "A", "arena_wins", 500),
    ("arena_win_2500", "闘神", "arena", "S", "arena_wins", 2500),
    ("arena_win_5000", "永劫の覇者", "arena", "S", "arena_wins", 5000),
    ("arena_streak_20", "常勝の剣", "arena", "B", "arena_win_streak", 20),
    ("arena_streak_100", "絶対王者", "arena", "S", "arena_win_streak", 100),

    # 装備・合成：10種類
    ("equipment_1", "鍛冶の第一歩", "equipment", "F", "enhancement_level", 1),
    ("equipment_3", "鍛冶見習い", "equipment", "E", "enhancement_level", 3),
    ("equipment_7", "名工", "equipment", "C", "enhancement_level", 7),
    ("equipment_12", "至高の職人", "equipment", "A", "enhancement_level", 12),
    ("equipment_25", "神器を極めし者", "equipment", "S", "enhancement_level", 25),
    ("synthesis_1", "錬成の始まり", "equipment", "F", "synthesis_count", 1),
    ("synthesis_success_100", "錬成職人", "equipment", "D", "synthesis_success", 100),
    ("synthesis_success_1000", "錬成の匠", "equipment", "B", "synthesis_success", 1000),
    ("synthesis_super_10", "幸運の錬成師", "equipment", "C", "synthesis_super", 10),
    ("synthesis_super_1000", "奇跡の支配者", "equipment", "S", "synthesis_super", 1000),

    # 釣り：6種類
    ("fishing_10", "湖畔の初心者", "fishing", "F", "fishing_count", 10),
    ("fishing_50", "湖畔の旅人", "fishing", "F", "fishing_count", 50),
    ("fishing_500", "熟練の釣り師", "fishing", "D", "fishing_count", 500),
    ("fishing_5000", "水面を知る者", "fishing", "B", "fishing_count", 5000),
    ("fishing_50000", "海の賢者", "fishing", "S", "fishing_count", 50000),
    ("fishing_100000", "海神", "fishing", "S", "fishing_count", 100000),

    # 経済：10種類
    ("gold_1000", "小さな財産", "economy", "F", "gold", 1000),
    ("gold_3000", "蓄財の第一歩", "economy", "F", "gold", 3000),
    ("gold_5000", "貯蓄家", "economy", "E", "gold", 5000),
    ("gold_10000", "資産家", "economy", "D", "gold", 10000),
    ("gold_30000", "財を築く者", "economy", "C", "gold", 30000),
    ("gold_50000", "富裕層", "economy", "B", "gold", 50000),
    ("gold_100000", "大富豪", "economy", "A", "gold", 100000),
    ("gold_300000", "黄金の商人", "economy", "S", "gold", 300000),
    ("gold_500000", "財界の王", "economy", "S", "gold", 500000),
    ("gold_1000000", "黄金の支配者", "economy", "S", "gold", 1000000),
]


# 隠し実績：5種類
HIDDEN_ACHIEVEMENTS = [
    ("hidden_reincarnation_77", "七の導き", "other", "B", "reincarnation", 77),
    ("hidden_explore_7777", "幸運の放浪者", "other", "A", "exploration_count", 7777),
    ("hidden_arena_777", "勝利の星", "other", "A", "arena_wins", 777),
    ("hidden_synthesis_7777", "錬成の奇術師", "other", "S", "synthesis_count", 7777),
    ("hidden_fishing_7777", "七海の祝福", "other", "S", "fishing_count", 7777),
]


DESCRIPTION_FORMATS = {
    "level": "Lv.{target}に到達する。",
    "reincarnation": "回帰を累計{target}回達成する。",
    "exploration_count": "探索を累計{target}回行う。",
    "arena_wins": "闘技場で通算{target}勝する。",
    "arena_win_streak": "闘技場で{target}連勝する。",
    "enhancement_level": "装備強化+{target}に到達する。",
    "synthesis_count": "装備合成を累計{target}回行う。",
    "synthesis_success": "装備合成で累計{target}回成功する。",
    "synthesis_super": "装備合成で超大成功を累計{target}回達成する。",
    "fishing_count": "釣りを累計{target}回プレイする。",
    "gold": "所持Qが{target}Q以上に到達する。",
}


def seed_achievements(apps, schema_editor):

    Achievement = apps.get_model(
        "achievements",
        "Achievement",
    )

    db = schema_editor.connection.alias

    assert len(ACHIEVEMENTS) == 48
    assert len(HIDDEN_ACHIEVEMENTS) == 5

    rows = ACHIEVEMENTS + HIDDEN_ACHIEVEMENTS

    hidden_codes = {
        row[0] for row in HIDDEN_ACHIEVEMENTS
    }

    for index, row in enumerate(rows, start=1):

        code, title, category, rank, condition, target = row

        Achievement.objects.using(db).get_or_create(
            code=code,
            defaults={
                "name": title,
                "title_name": title,
                "description": DESCRIPTION_FORMATS[
                    condition
                ].format(target=f"{target:,}"),
                "category": category,
                "rank": rank,
                "condition_type": condition,
                "target_value": target,
                "display_order": 2000 + index,
                "is_active": True,
                "is_hidden": code in hidden_codes,
                "is_secret": False,
            },
        )

    # 完全隠し実績：実績全収集
    Achievement.objects.using(db).get_or_create(
        code="secret_all_achievements",
        defaults={
            "name": "完全制覇",
            "title_name": "万象を極めし者",
            "description": "この世界に刻まれた、すべての証を集めし者。",
            "category": "other",
            "rank": "S",
            "condition_type": "all_achievements",
            "target_value": 1,
            "display_order": 9999,
            "is_active": True,
            "is_hidden": True,
            "is_secret": True,
        },
    )


class Migration(migrations.Migration):

    dependencies = [
        ("achievements", "0006_achievement_is_secret_and_more"),
    ]

    operations = [
        migrations.RunPython(
            seed_achievements,
            migrations.RunPython.noop,
        ),
    ]
