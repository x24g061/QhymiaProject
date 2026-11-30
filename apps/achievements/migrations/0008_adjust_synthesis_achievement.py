from django.db import migrations


def adjust_achievement(apps, schema_editor):
    Achievement = apps.get_model(
        "achievements",
        "Achievement",
    )

    Achievement.objects.using(
        schema_editor.connection.alias
    ).filter(
        code="synthesis_super_1000",
    ).update(
        target_value=500,
        description="装備合成で超大成功を累計500回達成する。",
    )


def reverse_adjustment(apps, schema_editor):
    Achievement = apps.get_model(
        "achievements",
        "Achievement",
    )

    Achievement.objects.using(
        schema_editor.connection.alias
    ).filter(
        code="synthesis_super_1000",
    ).update(
        target_value=1000,
        description="装備合成で超大成功を累計1,000回達成する。",
    )


class Migration(migrations.Migration):

    dependencies = [
        ("achievements", "0007_expand_achievements"),
    ]

    operations = [
        migrations.RunPython(
            adjust_achievement,
            reverse_adjustment,
        ),
    ]
