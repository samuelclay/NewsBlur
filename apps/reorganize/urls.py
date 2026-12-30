from django.urls import re_path

from . import views

urlpatterns = [
    re_path(r"^status$", views.status, name="reorganize-status"),
    re_path(r"^locks$", views.save_locks, name="reorganize-locks"),
    re_path(r"^propose$", views.propose, name="reorganize-propose"),
    re_path(r"^decisions$", views.save_decisions, name="reorganize-decisions"),
    re_path(r"^revise$", views.revise, name="reorganize-revise"),
    re_path(r"^apply$", views.apply_proposal, name="reorganize-apply"),
    re_path(r"^undo$", views.undo_proposal, name="reorganize-undo"),
    re_path(r"^prompt$", views.prompt_event, name="reorganize-prompt"),
]
