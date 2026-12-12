from django.conf.urls import url
from oauth2_provider import views as op_views

from apps.notifications import views

urlpatterns = [
    url(r"^$", views.notifications_by_feed, name="notifications-by-feed"),
    url(r"^feed/?$", views.set_notifications_for_feed, name="set-notifications-for-feed"),
    url(r"^classifier/?$", views.set_classifier_notification, name="set-classifier-notification"),
    url(r"^classifiers/?$", views.get_classifier_notifications, name="get-classifier-notifications"),
    url(r"^apns_token/?$", views.set_apns_token, name="set-apns-token"),
    url(r"^android_token/?$", views.set_android_token, name="set-android-token"),
    url(r"^device/forget/?$", views.forget_device, name="notification-device-forget"),
    url(r"^device/?$", views.device, name="notification-device"),
    url(r"^test/?$", views.send_test_notification, name="notification-test"),
    url(r"^test_ack/?$", views.test_ack, name="notification-test-ack"),
    url(r"^test/(?P<test_id>[^/]+)/?$", views.test_status, name="notification-test-status"),
    url(r"^test_email/(?P<token>[^/]+)/?$", views.test_email_received, name="notification-test-email"),
    url(r"^health/?$", views.health, name="notification-health"),
    url(r"^web_push/?$", views.web_push_key, name="notification-web-push"),
    url(r"^force_push/?$", views.force_push, name="force-push-notification"),
]
