from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("achievements", "0009_achievement_is_limited_and_more")]

    operations = [
        migrations.AlterField(
            model_name="achievementstats",
            name="max_enhancement_level",
            field=models.PositiveBigIntegerField(default=0),
        ),
    ]
