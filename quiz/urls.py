from django.urls import path

from . import views

urlpatterns = [
    path("", views.index, name="index"),
    path("api/home/", views.home),
    path("api/ping/", views.ping),
    path("api/sessions/", views.start_session),
    path("api/sessions/<int:pk>/", views.session_detail),
    path("api/sessions/<int:pk>/q/<int:index>/", views.question),
    path("api/sessions/<int:pk>/answer/", views.answer),
    path("api/sessions/<int:pk>/result/", views.result),
    path("api/me/", views.my_stats),
    path("api/account/", views.account),
    path("api/payments/", views.create_payment),
    path("api/promo/", views.promo_code),
    path("staff/receipt/<int:pk>/", views.receipt_image, name="receipt_image"),
]
