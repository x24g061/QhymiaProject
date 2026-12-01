from django.db import migrations


# 0018の文言と、戦術画面に表示する新しい説明文。
DESCRIPTIONS = {
    "frost_armor": (
        "一定期間、魔法ダメージを軽減する。属性有利時は効果が高まる。",
        "一定期間、受ける魔法ダメージを軽減する。水属性が有利な魔法に対しては、さらに軽減効果が高まる。",
    ),
    "purification": (
        "ランダムな弱体効果を解除し、次に受ける弱体効果を無効化する。",
        "自身に付与された弱体効果をランダムに一つ解除し、次に受ける弱体効果を無効化する。",
    ),
    "resurrection": (
        "戦闘不能の味方を復活させる。戦闘中の使用回数には制限がある。",
        "自身に復活効果を付与し、戦闘不能時に一定量のHPで復活する。一度の戦闘で発動を試みられるのは一回のみ。",
    ),
    "surprise_attack": (
        "成功すると強力な物理攻撃を行う。失敗すると自身がダメージを受ける。",
        "一定確率で強力な物理攻撃を行う。失敗すると自身がダメージを受け、戦闘不能になると攻撃を終了する。",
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
    dependencies = [("battle", "0019_boss_balance_final_v33")]
    operations = [migrations.RunPython(update_descriptions, restore_descriptions)]
