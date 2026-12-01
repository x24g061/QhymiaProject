from django.db import migrations


def seed_acherodia(apps, schema_editor):

    RaidBoss = apps.get_model("raid", "RaidBoss")

    RaidBoss.objects.using(
        schema_editor.connection.alias
    ).get_or_create(
        code="acherodia",
        defaults={
            "name": "アケロディア",
            "epithet": "深淵より顕現せし災厄",
            "description": (
                "世界の深淵に封印されていた規格外の怪物。"
                "その存在は世界の理すらも侵食する。"
            ),
            "level": 9999,
            "max_hp": 1000000000,
            "max_mp": 10000000,
            "strength": 100000,
            "intelligence": 100000,
            "dexterity": 50000,
            "agility": 30000,
            "vitality": 100000,
            "luck": 9999,
            "attribute": "none",
            "is_enabled": True,
        },
    )


class Migration(migrations.Migration):

    dependencies = [
        ("raid", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(
            seed_acherodia,
            migrations.RunPython.noop,
        ),
    ]
