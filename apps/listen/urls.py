from django.urls import re_path

from . import views

# /listen/stream/<job>.mp3 is served by the node stream server (node/listen.coffee), routed there by HAProxy.
urlpatterns = [
    re_path(r"^voices$", views.listen_voices, name="listen-voices"),
    re_path(r"^library$", views.listen_library, name="listen-library"),
    re_path(r"^manifest$", views.listen_manifest, name="listen-manifest"),
    re_path(r"^segment$", views.listen_segment, name="listen-segment"),
    re_path(r"^preview$", views.listen_preview, name="listen-preview"),
    re_path(r"^usage$", views.listen_usage, name="listen-usage"),
    re_path(r"^staff_usage$", views.listen_staff_usage, name="listen-staff-usage"),
    re_path(r"^progress$", views.listen_progress, name="listen-progress"),
]
