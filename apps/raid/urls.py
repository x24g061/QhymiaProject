from django.urls import path

from . import views


app_name = "raid"

urlpatterns = [

    path(
        "treasure/",
        views.raid_treasure,
        name="treasure",
    ),

    path(
        "treasure/open/",
        views.raid_treasure_open,
        name="treasure_open",
    ),


    path(
        "exchange/",
        views.raid_exchange,
        name="exchange",
    ),

    path(
        "exchange/execute/",
        views.raid_exchange_execute,
        name="exchange_execute",
    ),


    path(
        "result/<int:history_id>/",
        views.raid_battle_result,
        name="battle_result",
    ),


    path(
        "history/",
        views.raid_history,
        name="history",
    ),

    path(
        "history/<int:session_id>/",
        views.raid_history_detail,
        name="history_detail",
    ),


    path(
        "rewards/",
        views.raid_rewards,
        name="rewards",
    ),

    path(
        "rewards/claim/",
        views.raid_claim_reward,
        name="claim_reward",
    ),


    path(
        "",
        views.raid_home,
        name="home",
    ),

    path(
        "challenge/",
        views.raid_challenge,
        name="challenge",
    ),

    path(
        "admin/action/",
        views.admin_raid_action,
        name="admin_action",
    ),
]
