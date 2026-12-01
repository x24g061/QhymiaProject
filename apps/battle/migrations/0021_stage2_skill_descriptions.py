from django.db import migrations


DESCRIPTIONS = {
    "solid_stance": (
        "味方への単体攻撃を代わりに受け、自身の被ダメージを軽減する。",
        "一定期間、自身が受ける物理ダメージを軽減する。",
    ),
    "one_hit_kill": (
        "強力な物理攻撃を行うが、次の行動ができなくなる。",
        "強力な物理攻撃を行うが、次の行動を反動で休む。他の行動不能効果と反動は同時に消化される。",
    ),
    "stealth": (
        "自身の回避率を上昇させる。回避率には上限がある。",
        "戦闘終了まで自身の回避率を上昇させる。効果中はシャドウステップが確実に発動する。",
    ),
    "poison_dagger": (
        "物理攻撃を行い、命中時に一定確率で毒を付与し、敵のDEXを低下させる。",
        "物理攻撃を行い、命中した敵のDEXを一定期間低下させる。さらに一定確率で毒を付与する。",
    ),
    "principle_of_freedom": (
        "プリセット中は常時発動し、行動するたびに有効ステータスが上昇する。上昇量には上限がある。",
        "戦術に登録することで、自身の行動終了ごとにSTR・INT・DEX・AGI・VIT・LUKが上昇する。効果には上限があり、重複しない。",
    ),
}


def update_descriptions(apps, schema_editor):
    skills = apps.get_model("battle", "Skill").objects.using(schema_editor.connection.alias)
    for code, (_, current) in DESCRIPTIONS.items():
        skills.filter(code=code).update(description=current)


def restore_descriptions(apps, schema_editor):
    skills = apps.get_model("battle", "Skill").objects.using(schema_editor.connection.alias)
    for code, (previous, _) in DESCRIPTIONS.items():
        skills.filter(code=code).update(description=previous)


class Migration(migrations.Migration):
    dependencies = [("battle", "0020_complete_skill_descriptions")]
    operations = [migrations.RunPython(update_descriptions, restore_descriptions)]
