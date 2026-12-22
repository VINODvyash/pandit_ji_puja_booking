from django.urls import path

from . import views

urlpatterns = [
    path("pandits", views.PanditListView.as_view()),
    path("admin/pandits", views.AdminPanditListView.as_view()),
    path("admin/pandits/<int:pandit_id>", views.AdminPanditDetailView.as_view()),
]
