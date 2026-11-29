"""Category views: browse and subscribe to feed categories."""

from apps.categories.models import MCategory
from apps.reader.folders import own_top_level_title, team_root_title
from apps.reader.models import UserSubscriptionFolders
from apps.team.folder_requests import TeamFolderRequest
from utils import json_functions as json
from utils.user_functions import ajax_login_required


@json.json_view
def all_categories(request):
    categories = MCategory.serialize()

    return categories


@ajax_login_required
@json.json_view
def subscribe(request):
    user = request.user
    categories = MCategory.serialize()
    category_titles = [c["title"] for c in categories["categories"]]
    subscribe_category_titles = request.POST.getlist("category") or request.POST.getlist("category[]")

    invalid_category_title = False
    for category_title in subscribe_category_titles:
        if category_title not in category_titles:
            invalid_category_title = True

    if not subscribe_category_titles or invalid_category_title:
        message = "Choose one or more of these categories: %s" % ", ".join(category_titles)
        return dict(code=-1, message=message)

    # views.py: a category's folder never takes the title of the team's top level folder (apps/reader/folders.py).
    root_title = team_root_title(user)
    for category_title in subscribe_category_titles:
        MCategory.subscribe(user.pk, category_title, own_top_level_title(category_title, root_title))

    usf = UserSubscriptionFolders.objects.get(user=user.pk)
    # views.py: the web redraws its folders from these, the team's included (apps/team/folder_requests.py).
    team_request = TeamFolderRequest.of(user, usf)

    return dict(
        code=1,
        message="Subscribed to %s %s"
        % (
            len(subscribe_category_titles),
            "category" if len(subscribe_category_titles) == 1 else "categories",
        ),
        folders=team_request.resolved.tree if team_request else json.decode(usf.folders),
    )
