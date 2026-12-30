from django.urls import re_path

from apps.describe import views

urlpatterns = [
    re_path(r"^lookup/?$", views.lookup_search, name="describe-lookup"),
    re_path(r"^start/?$", views.start_search, name="describe-start"),
    re_path(r"^status/?$", views.search_status, name="describe-status"),
    re_path(r"^history/?$", views.search_history, name="describe-history"),
    re_path(r"^delete/?$", views.delete_search, name="describe-delete"),
]
