from django.contrib.auth.views import LogoutView
from django.urls import path
from django.views.generic import RedirectView

from . import accounts, api, extras, payments, recovery, views

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="list"), name="home"),
    path("accounts/signup/", views.signup, name="signup"),
    path("accounts/login/", views.PlayerLogin.as_view(), name="login"),
    path("accounts/forgot-password/", recovery.forgot, name="forgot"),
    path("accounts/email/", recovery.link, name="link_email"),
    path("accounts/verify-email/", recovery.email_check, name="email_check"),
    path("accounts/new-password/", recovery.password_new, name="password_new"),
    path("accounts/logout/", LogoutView.as_view(), name="logout"),
    path("matches/", views.list_view, name="list"),
    path("matches/new/", views.create, name="create"),
    path("matches/<int:pk>/", views.detail, name="detail"),
    path("matches/<int:pk>/host/", views.host, name="host"),
    path("matches/<int:pk>/settlement/", views.settlement, name="settlement"),
    path("matches/<int:pk>/host/meetup/", views.meetup_edit, name="meetup_edit"),
    path("matches/<int:pk>/chat/<int:booking_id>/", views.chat, name="chat"),
    path("accounts/settings/", accounts.settings_page, name="preferences"),
    path("me/alerts/", accounts.inbox, name="inbox"),
    path("matches/<int:pk>/contact/", extras.contact, name="contact"),
    path("matches/<int:pk>/proof/", extras.proof_image, name="proof"),
    path(
        "matches/<int:pk>/payment-picture/",
        extras.proof_image,
        {"payment": True},
        name="payment_picture",
    ),
    path("matches/<int:pk>/reviews/", extras.reviews, name="reviews"),
    path("matches/<int:pk>/settlement/upi/", payments.add_upi, name="add_upi"),
    path(
        "matches/<int:pk>/settlement/<int:booking_id>/", payments.update, name="payment_action"
    ),
    path(
        "matches/<int:pk>/settlement/<int:booking_id>/screenshot/",
        payments.evidence,
        name="evidence",
    ),
    path(
        "matches/<int:pk>/settlement/<int:booking_id>/chat/",
        views.chat,
        {"payment_only": True},
        name="payment_chat",
    ),
    path("me/", views.mine, name="mine"),
    path("api/matches/<int:pk>/", api.endpoint, name="summary"),
    path("api/matches/<int:pk>/<slug:action>/", api.endpoint, name="command"),
]
