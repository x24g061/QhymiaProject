from django.urls import path

from .views import monitor_dashboard


app_name = "anti_bot"

urlpatterns = [
    path("", monitor_dashboard, name="dashboard"),
]
