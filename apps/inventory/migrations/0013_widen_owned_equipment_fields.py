from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0012_add_debug_burger")]

    operations = [
        migrations.AlterField(
            model_name="ownedequipment",
            name="battle_power",
            field=models.PositiveBigIntegerField(),
        ),
        migrations.AlterField(
            model_name="ownedequipment",
            name="enhancement_level",
            field=models.PositiveBigIntegerField(default=0),
        ),
    ]
