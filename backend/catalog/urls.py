from django.urls import path

from . import views

urlpatterns = [
    path("pujas", views.PujaListView.as_view()),
    path("pujas/<str:slug>", views.PujaDetailView.as_view()),
    path("festivals", views.FestivalListView.as_view()),
    path("admin/pujas", views.AdminPujaListView.as_view()),
    path("admin/pujas/<str:slug>", views.AdminPujaDetailView.as_view()),
]
