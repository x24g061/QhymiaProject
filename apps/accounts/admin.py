from django.contrib import admin

from .growth import enforce_character_exp_limits
from .models import Character


@admin.register(Character)
class CharacterAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "name",
        "level",
        "gold",
    )

    search_fields = (
        "name",
    )

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        # Djangoの変更フォームはPOST全体をトランザクションで処理する。
        if request.method == "POST" and request.resolver_match.url_name == "accounts_character_change":
            return queryset.select_for_update()
        return queryset

    def save_model(self, request, obj, form, change):
        enforce_character_exp_limits(obj)
        super().save_model(request, obj, form, change)
