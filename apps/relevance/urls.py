from django.conf.urls import url

from apps.relevance import views

urlpatterns = [
    url(r"^feedback/?$", views.save_feedback, name="relevance-feedback"),
    url(r"^history/?$", views.feedback_history, name="relevance-history"),
    url(r"^contributions/?$", views.contributions, name="relevance-contributions"),
    url(r"^remove_contribution/?$", views.remove_contribution, name="relevance-remove-contribution"),
]
