from django.db import migrations


def seed_parts(apps, schema_editor):

    RaidBoss = apps.get_model("raid", "RaidBoss")
    RaidBossPart = apps.get_model("raid", "RaidBossPart")

    db = schema_editor.connection.alias

    boss = RaidBoss.objects.using(db).get(
        code="acherodia",
    )

    parts = [
        (
            "abyss_eye",
            "深淵の眼",
            10,
            "INT30%低下・DEX50%低下・時空侵蝕封印",
            False,
        ),
        (
            "left_arm",
            "左腕",
            5,
            "STR20%低下・深淵裂爪の威力低下",
            False,
        ),
        (
            "right_arm",
            "右腕",
            5,
            "STR20%低下・深淵裂爪の威力低下",
            False,
        ),
        (
            "outer_shell",
            "背部外殻",
            10,
            "VIT30%低下・理外結界封印",
            False,
        ),
        (
            "origin_core",
            "原初の心核",
            20,
            "被ダメージ50%増加・生命侵喰封印",
            True,
        ),
    ]

    for order, data in enumerate(parts, start=1):

        code, name, ratio, description, locked = data

        RaidBossPart.objects.using(db).get_or_create(
            boss=boss,
            code=code,
            defaults={
                "name": name,
                "hp_ratio": ratio,
                "description": description,
                "requires_other_parts": locked,
                "display_order": order,
            },
        )


class Migration(migrations.Migration):

    dependencies = [
        ("raid", "0003_raidbosspart_raidsessionpart_raidpartcontribution_and_more"),
    ]

    operations = [
        migrations.RunPython(
            seed_parts,
            migrations.RunPython.noop,
        ),
    ]
