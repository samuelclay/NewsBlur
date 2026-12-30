from django.urls import re_path

from apps.timeless import views

urlpatterns = [
    re_path(r"^stories/?$", views.load_timeless_stories, name="timeless-stories"),
    re_path(r"^themes/?$", views.load_timeless_themes, name="timeless-themes"),
    re_path(r"^feedback/?$", views.save_timeless_feedback, name="timeless-feedback"),
    re_path(r"^telemetry/?$", views.record_timeless_telemetry, name="timeless-telemetry"),
    re_path(r"^interests/?$", views.update_timeless_interests, name="timeless-interests"),
    re_path(
        r"^search_history/delete/?$",
        views.delete_timeless_search_history,
        name="timeless-search-history-delete",
    ),
]
