"""正式ボス12体を開発者指定の Ver.3.3 Final に更新する。"""
from importlib import import_module

from django.db import migrations


BALANCE_FIELDS = (
    "attribute", "max_hp", "max_mp", "strength", "intelligence", "dexterity",
    "agility", "vitality", "luck", "max_stamina",
)

# 名前、(属性、HP、MP、STR、INT、DEX、AGI、VIT、LUK、ST)、スキル使用順。
BOSSES = {
    1: ("キングスライム", ("water", 150, 10, 26, 8, 18, 21, 12, 6, 100), []),
    2: ("グレートウルフ", ("neutral", 700, 0, 52, 8, 75, 105, 25, 21, 130), []),
    3: ("グランドゴーレム", ("rock", 1060, 0, 90, 15, 30, 25, 115, 13, 160), []),
    4: ("ケイブドラゴン", ("dark", 2600, 150, 155, 99, 82, 75, 118, 65, 180), []),
    5: ("イフリート", ("fire", 3900, 220, 325, 135, 125, 120, 125, 90, 200), []),
    6: ("リヴァイアサン", ("water", 6600, 2400, 578, 900, 320, 365, 480, 260, 240), []),
    7: (
        "アルラウネ",
        ("grass", 29000, 7000, 580, 1600, 630, 500, 1300, 470, 270),
        ["poison_arrow", "stella", "sleep_arrow", "healing_shield"],
    ),
    8: (
        "タイタン",
        ("rock", 75000, 4600, 2025, 1500, 1267, 700, 3270, 380, 310),
        ["steel_body", "true_fist", "counter_stance", "shock_wave", "solid_stance"],
    ),
    9: (
        "イグニス",
        ("fire", 72000, 15000, 2650, 1600, 1950, 2200, 1650, 1280, 320),
        ["fighting_spirit", "rapid_barrage", "flare_blade", "hunter_eye", "fire"],
    ),
    10: (
        "アビスデーモン",
        ("dark", 114514, 28000, 4100, 4100, 2510, 2350, 2754, 1750, 340),
        ["megido", "stealth", "shadow_step", "strike_core", "one_hit_kill"],
    ),
    11: (
        "セレスティア",
        ("light", 160000, 41000, 3200, 6000, 2950, 2400, 2800, 2300, 370),
        ["judgement", "stella", "healing_shield", "anti_jail"],
    ),
    12: (
        "アポカリプス",
        ("neutral", 196666, 66666, 6666, 6666, 6666, 3666, 4666, 3666, 666),
        ["flare_blade", "megido", "steel_body", "rapid_shot", "principle_of_freedom"],
    ),
}


def update_bosses(apps, schema_editor, data):
    Enemy = apps.get_model("battle", "Enemy")
    manager = Enemy.objects.using(schema_editor.connection.alias)
    targets = manager.select_for_update().filter(floor__in=data, is_boss=True)
    bosses = {}
    for boss in targets.order_by("floor", "pk"):
        if boss.floor in bosses:
            raise RuntimeError(f"{boss.floor}階のボスが複数登録されています。")
        bosses[boss.floor] = boss

    for floor, (name, stats, skill_codes) in data.items():
        boss = bosses.get(floor)
        if boss is None:
            raise RuntimeError(f"{floor}階のボスが登録されていません。")
        if boss.name != name:
            raise RuntimeError(f"{floor}階のボス名が正式カタログと一致しません（期待値: {name}）。")
        for field, value in zip(BALANCE_FIELDS, stats, strict=True):
            setattr(boss, field, value)
        boss.skill_codes = skill_codes

    manager.bulk_update(bosses.values(), [*BALANCE_FIELDS, "skill_codes"])


def apply_balance(apps, schema_editor):
    Skill = apps.get_model("battle", "Skill")
    required = {code for _, _, codes in BOSSES.values() for code in codes}
    registered = Skill.objects.using(schema_editor.connection.alias).filter(code__in=required)
    missing = required.difference(registered.values_list("code", flat=True))
    if missing:
        raise RuntimeError(f"正式ボスのスキルが未登録です: {', '.join(sorted(missing))}")
    update_bosses(apps, schema_editor, BOSSES)


def restore_balance(apps, schema_editor):
    # 旧正式値は適用済みの 0017 に固定する。個別編集値は復元対象外。
    v1 = import_module("apps.battle.migrations.0017_boss_balance_v1")
    previous = {
        floor: (row["name"], tuple(row[field] for field in BALANCE_FIELDS), row["skill_codes"])
        for floor, row in v1.BOSSES.items()
    }
    update_bosses(apps, schema_editor, previous)


class Migration(migrations.Migration):
    dependencies = [("battle", "0018_update_skill_descriptions")]
    operations = [migrations.RunPython(apply_balance, restore_balance, atomic=True)]
