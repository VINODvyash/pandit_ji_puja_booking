from django.urls import path

from . import portal, views

urlpatterns = [
    path("pandits", views.PanditListView.as_view()),
    path("admin/pandits", views.AdminPanditListView.as_view()),
    path("admin/pandits/<int:pandit_id>", views.AdminPanditDetailView.as_view()),
    path("admin/pandits/<int:pandit_id>/login", portal.AdminPanditLoginView.as_view()),
    path("admin/pandits/<int:pandit_id>/payouts", portal.AdminPayoutView.as_view()),
    path("pandit/me", portal.PanditHomeView.as_view()),
    path("pandit/leave", portal.PanditLeaveView.as_view()),
]
