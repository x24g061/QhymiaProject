from django.urls import path

from .views import monitor_dashboard
from .enforcement_views import enforcement_detail
from .warning_views import warning_detail


app_name = "anti_bot"

urlpatterns = [
    path("", monitor_dashboard, name="dashboard"),
    path("warning/", warning_detail, name="warning"),
    path(
        "enforcement/<int:user_id>/",
        enforcement_detail,
        name="enforcement",
    ),
]
