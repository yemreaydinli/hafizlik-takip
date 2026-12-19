from django.urls import path
from django.views.generic import RedirectView
from . import views

app_name = "core"

urlpatterns = [
    path("", views.DashboardView.as_view(), name="dashboard"),
    path("yedek/", views.BackupView.as_view(), name="backup"),
    # Eski /ayarlar/ sekmesi açık kalmış tarayıcıları 404'te bırakmak yerine yeni yerine (/admin/) yönlendir.
    path("ayarlar/", RedirectView.as_view(url="/admin/", permanent=False)),
]
