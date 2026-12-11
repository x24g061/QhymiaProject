from django.urls import path

from . import views


app_name = "divine_field"


urlpatterns = [

    path(
        "",
        views.index,
        name="index",
    ),

    path(
        "npc/start/",
        views.start_npc_battle,
        name="start_npc_battle",
    ),

    path(
        "battle/",
        views.battle,
        name="battle",
    ),

    path(
        "battle/reset/",
        views.reset_battle,
        name="reset_battle",
    ),

    path(
        "battle/card/",
        views.use_card,
        name="use_card",
    ),

    path(
        "battle/defend/",
        views.defend,
        name="defend",
    ),

    path(
        "battle/pray/",
        views.pray_action,
        name="pray",
    ),

    path(
        "battle/advance/",
        views.advance_action,
        name="advance",
    ),

]