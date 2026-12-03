from django.db import migrations, models


def update_acherodia_hp(apps, schema_editor):
    RaidBoss = apps.get_model("raid", "RaidBoss")

    RaidBoss.objects.using(
        schema_editor.connection.alias
    ).filter(
        code="acherodia",
    ).update(
        max_hp=10_000_000_000,
    )


def restore_acherodia_hp(apps, schema_editor):
    RaidBoss = apps.get_model("raid", "RaidBoss")

    RaidBoss.objects.using(
        schema_editor.connection.alias
    ).filter(
        code="acherodia",
        max_hp=10_000_000_000,
    ).update(
        max_hp=1_000_000_000,
    )


class Migration(migrations.Migration):

    dependencies = [
        ("raid", "0012_enable_raid_treasure"),
    ]

    operations = [
        migrations.AlterField(
            model_name="raidboss",
            name="max_hp",
            field=models.PositiveBigIntegerField(
                default=10_000_000_000,
            ),
        ),
        migrations.RunPython(
            update_acherodia_hp,
            restore_acherodia_hp,
        ),
    ]
