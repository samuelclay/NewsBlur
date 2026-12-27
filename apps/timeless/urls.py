from django.conf.urls import url

from apps.timeless import views

urlpatterns = [
    url(r"^stories/?$", views.load_timeless_stories, name="timeless-stories"),
    url(r"^themes/?$", views.load_timeless_themes, name="timeless-themes"),
    url(r"^feedback/?$", views.save_timeless_feedback, name="timeless-feedback"),
    url(r"^telemetry/?$", views.record_timeless_telemetry, name="timeless-telemetry"),
    url(r"^interests/?$", views.update_timeless_interests, name="timeless-interests"),
    url(
        r"^search_history/delete/?$",
        views.delete_timeless_search_history,
        name="timeless-search-history-delete",
    ),
]
