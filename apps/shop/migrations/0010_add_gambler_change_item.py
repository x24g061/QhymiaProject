from django.db import migrations


ITEM_NAME = "ギャンブラーの職業変更証"


def add_gambler_change_item(apps, schema_editor):
    Item = apps.get_model("inventory", "Item")
    ShopStock = apps.get_model("shop", "ShopStock")

    item, _ = Item.objects.update_or_create(
        name=ITEM_NAME,
        defaults={
            "description": "使用すると職業をギャンブラーに変更する。",
            "category": "consumable",
            "buy_price": 1000,
            "sell_price": 0,
            "is_usable": True,
            "npc_purchasable": True,
            "npc_sellable": False,
            "market_sellable": False,
        },
    )

    ShopStock.objects.update_or_create(
        item=item,
        defaults={
            "stock": 9999,
            "sale_price": 1000,
            "is_available": True,
        },
    )


def remove_gambler_change_item(apps, schema_editor):
    Item = apps.get_model("inventory", "Item")
    ShopStock = apps.get_model("shop", "ShopStock")

    connection = schema_editor.connection
    db = connection.alias

    item = Item.objects.using(db).filter(
        name=ITEM_NAME
    ).first()

    if item is None:
        return

    tables = set(connection.introspection.table_names())

    # 存在する関連テーブルだけを確認する。
    for relation in Item._meta.related_objects:
        model = relation.related_model

        if model == ShopStock:
            continue

        if model._meta.db_table not in tables:
            continue

        if not (
            relation.one_to_many
            or relation.one_to_one
        ):
            continue

        field = relation.field

        if model._base_manager.using(db).filter(
            **{field.attname: item.pk}
        ).exists():
            raise RuntimeError(
                "ギャンブラーの職業変更証に関連データが"
                "存在するため、安全に逆適用できません。"
            )

    ShopStock.objects.using(db).filter(
        item_id=item.pk
    ).delete()

    # 削除済みテーブルへのORM参照を避ける。
    # DBの外部キー制約は維持する。
    table = connection.ops.quote_name(
        Item._meta.db_table
    )
    column = connection.ops.quote_name(
        Item._meta.pk.column
    )

    with connection.cursor() as cursor:
        cursor.execute(
            f"DELETE FROM {table} WHERE {column} = %s",
            [item.pk],
        )


class Migration(migrations.Migration):

    dependencies = [
        ("shop", "0009_alter_marketlisting_owned_equipment"),
        ("accounts", "0029_alter_character_job"),
    ]

    operations = [
        migrations.RunPython(
            add_gambler_change_item,
            remove_gambler_change_item,
        ),
    ]
