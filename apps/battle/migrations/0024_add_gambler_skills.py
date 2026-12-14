from django.db import migrations


SKILLS = [
    (
        "dice_roll",
        "ダイスロール",
        "physical",
        5,
        80,
        "運命のダイスを振り、出目に応じた攻撃を行う。",
    ),
    (
        "coin_toss",
        "コイントス",
        "heal",
        8,
        80,
        "コインの表裏によって自身のHPが回復、または減少する。",
    ),
    (
        "russian_roulette",
        "ロシアンルーレット",
        "physical",
        10,
        80,
        "自傷の危険を伴う、運任せの高威力攻撃。",
    ),
    (
        "double_up",
        "ダブルアップ",
        "physical",
        15,
        80,
        "連続した賭けに挑み、成功するほど攻撃威力が上昇する。",
    ),
    (
        "all_in",
        "オールイン",
        "physical",
        20,
        100,
        "すべてを賭ける必殺技。大勝利か、すべてを失うか。",
    ),
]


def add_gambler_skills(apps, schema_editor):
    Skill = apps.get_model("battle", "Skill")

    for code, name, skill_type, mp, rate, description in SKILLS:
        Skill.objects.update_or_create(
            code=code,
            defaults={
                "name": name,
                "job": "gambler",
                "attribute": (
                    "none"
                    if skill_type == "heal"
                    else "neutral"
                ),
                "skill_type": skill_type,
                "mp_cost": mp,
                "activation_rate": rate,
                "is_passive": False,
                "description": description,
            },
        )



def remove_gambler_skills(apps, schema_editor):
    Skill = apps.get_model("battle", "Skill")
    SkillPreset = apps.get_model("battle", "SkillPreset")
    Character = apps.get_model("accounts", "Character")

    codes = [row[0] for row in SKILLS]

    skills = Skill.objects.filter(
        code__in=codes,
        job="gambler",
    )

    if SkillPreset.objects.filter(skill__in=skills).exists():
        raise RuntimeError(
            "ギャンブラーのスキルが戦術に登録されています。"
        )

    if Character.objects.filter(
        permanent_skills__in=skills
    ).exists():
        raise RuntimeError(
            "ギャンブラーのスキルを習得済みのキャラクターが存在します。"
        )

    skills.delete()


class Migration(migrations.Migration):

    dependencies = [
        ("battle", "0023_alter_skill_job"),
    ]

    operations = [
        migrations.RunPython(add_gambler_skills, remove_gambler_skills),
    ]
