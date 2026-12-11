from django.urls import path

from . import views as v

urlpatterns = [
    path("meta", v.MetaView.as_view()),
    path("captcha", v.CaptchaView.as_view()),
    path("pujas/<str:slug>/slots", v.SlotsView.as_view()),
    path("pujas/<str:slug>/calendar", v.CalendarView.as_view()),
    path("quote", v.QuoteView.as_view()),
    path("bookings", v.BookingCreateView.as_view()),
    path("me/bookings", v.MyBookingsView.as_view()),
    path("bookings/<str:order_id>", v.BookingDetailView.as_view()),
    path("bookings/<str:order_id>/payment-info", v.PaymentInfoView.as_view()),
    path("bookings/<str:order_id>/payments", v.PaymentSubmitView.as_view()),
    path("bookings/<str:order_id>/cancel", v.BookingCancelView.as_view()),
    path("bookings/<str:order_id>/history", v.BookingHistoryView.as_view()),
    path("admin/bookings", v.AdminBookingListView.as_view()),
    path("admin/bookings/<str:order_id>", v.AdminBookingDetailView.as_view()),
    path("admin/bookings/<str:order_id>/complete", v.AdminCompleteView.as_view()),
    path("admin/payments/<str:payment_id>/verify", v.AdminPaymentVerifyView.as_view()),
    path("admin/payments/<str:payment_id>/reject", v.AdminPaymentRejectView.as_view()),
    path("admin/blocks", v.AdminBlocksView.as_view()),
    path("admin/stats", v.AdminStatsView.as_view()),
    path("enquiries", v.EnquiryCreateView.as_view()),
    path("admin/enquiries", v.AdminEnquiryListView.as_view()),
    path("admin/enquiries/<str:enquiry_id>", v.AdminEnquiryDetailView.as_view()),
    path("admin/backups", v.AdminBackupListView.as_view()),
    path("admin/backups/<str:backup_id>/download", v.AdminBackupDownloadView.as_view()),
    path("admin/reindex", v.AdminReindexView.as_view()),
]
