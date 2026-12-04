from django.urls import path
from . import views


app_name = "battle"

urlpatterns = [
    path("", views.battle, name="battle"),

    path(
        "tactics/",
        views.tactics,
        name="tactics",
    ),
    path(
        "",
        views.battle,
        name="battle",
    ),

    path(
        "arena/",
        views.arena_battle,
        name="arena_battle",
    ),

    path(
        "arena/next-floor/",
        views.arena_next_floor,
        name="arena_next_floor",
    ),
    path(
        "arena/result/<int:history_id>/",
        views.arena_result,
        name="arena_result",
    ),
    path(
        "profile/<int:character_id>/",
        views.profile_battle,
        name="profile_battle",
    ),
    path(
        "monster-book/",
        views.monster_book,
        name="monster_book",
    ),
]
