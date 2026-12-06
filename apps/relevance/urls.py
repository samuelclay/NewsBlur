from django.conf.urls import url

from apps.relevance import views

urlpatterns = [
    url(r"^feedback/?$", views.save_feedback, name="relevance-feedback"),
    url(r"^history/?$", views.feedback_history, name="relevance-history"),
    url(r"^contributions/?$", views.contributions, name="relevance-contributions"),
    url(r"^remove_contribution/?$", views.remove_contribution, name="relevance-remove-contribution"),
    url(r"^why/?$", views.why, name="relevance-why"),
    url(r"^sites/?$", views.sites, name="relevance-sites"),
    url(r"^profile/?$", views.profile, name="relevance-profile"),
    url(r"^interests/?$", views.interests, name="relevance-interests"),
    url(r"^interest/?$", views.interest, name="relevance-interest"),
    url(r"^reset/?$", views.reset, name="relevance-reset"),
]
