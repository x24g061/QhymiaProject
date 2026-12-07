from itertools import batched

from django.db import migrations


# Ver.3.1の値を固定し、将来のゲーム内計算から独立させる。
POWER_BY_RANK = {
    "F": (12, 180),
    "E": (16, 180),
    "D": (26, 180),
    "C": (36, 180),
    "B": (46, 180),
    "A": (56, 190),
    "S": (86, 195),
}
MAX_BIGINT = 2**63 - 1
BATCH_SIZE = 1000


def recalculate_equipment_power(apps, schema_editor):
    database = schema_editor.connection.alias
    equipment = apps.get_model("inventory", "Equipment").objects.using(database)
    owned_equipment = apps.get_model("inventory", "OwnedEquipment")
    owned = owned_equipment.objects.using(database)

    unknown_ranks = sorted(set(equipment.exclude(rank__in=POWER_BY_RANK).values_list("rank", flat=True)))
    if unknown_ranks:
        raise ValueError(f"未対応の装備ランクがあるため移行を中止します: {unknown_ranks!r}")

    for rank, (base_power, _) in POWER_BY_RANK.items():
        equipment.filter(rank=rank).update(base_battle_power=base_power)

    rows = owned.order_by("pk").values_list("pk", "equipment__rank", "enhancement_level")
    for batch in batched(rows.iterator(chunk_size=BATCH_SIZE), BATCH_SIZE):
        updates = []
        for pk, rank, level in batch:
            base_power, multiplier = POWER_BY_RANK[rank]
            exponent = min(level, 12)
            power = base_power * multiplier**exponent // 100**exponent
            if level > 12:
                power_at_eleven = base_power * multiplier**11 // 100**11
                power += (level - 12) * (power - power_at_eleven)
            if not 0 <= power <= MAX_BIGINT:
                raise ValueError(f"所持装備ID {pk}の戦闘力がDBの保存可能範囲を超えます。")
            updates.append(owned_equipment(pk=pk, battle_power=power))
        owned.bulk_update(updates, ["battle_power"])


class Migration(migrations.Migration):
    dependencies = [("inventory", "0013_widen_owned_equipment_fields")]

    operations = [
        # 個別に設定された旧戦闘力はランク・強化値から復元できない。
        migrations.RunPython(recalculate_equipment_power),
    ]
