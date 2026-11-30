from django.db import migrations, models


def cap_existing_overflow_exp(apps, schema_editor):
    Character = apps.get_model("accounts", "Character")
    Character.objects.using(schema_editor.connection.alias).filter(
        level=100,
        exp__gt=2000,
    ).update(exp=2000)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0025_user_signup_bonus_pending")]

    operations = [
        migrations.AddField(
            model_name="character",
            name="pending_reincarnation_exp",
            field=models.PositiveSmallIntegerField(
                default=0,
                editable=False,
                help_text="今回の回帰後に受け取れる経験値",
            ),
        ),
        migrations.AddField(
            model_name="character",
            name="reincarnation_exp_generation",
            field=models.UUIDField(editable=False, null=True),
        ),
        migrations.AddConstraint(
            model_name="character",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(pending_reincarnation_exp=0)
                    | models.Q(pending_reincarnation_exp__range=(1, 2000), level__range=(1, 10))
                ),
                name="character_pending_reincarnation_exp_valid",
            ),
        ),
        # 逆移行で列は戻せるが、切り捨てたEXPは復元できない。
        migrations.RunPython(cap_existing_overflow_exp, reverse_code=migrations.RunPython.noop),
    ]
