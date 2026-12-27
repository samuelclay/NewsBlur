"""Static views: render static content pages and application manifests."""

import html
import json
import os
import re

import redis
import yaml
from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils.html import strip_tags

from apps.rss_feeds.models import Feed, MStory
from apps.search.models import SearchFeed
from apps.team import rates as team_rates
from apps.team.models import Team
from utils import log as logging


def _team_pricing_context():
    """Return current offered Premium Team & Enterprise dollar rates from apps/team/rates.py."""
    offered = team_rates.offered_rates()
    standard = offered.of(Team.PLAN_TEAM)
    enterprise = offered.of(Team.PLAN_TEAM_ENTERPRISE)
    return {
        "team_base": standard.base_cents // 100,
        "team_per_member": standard.teammate_cents // 100,
        "enterprise_base": enterprise.base_cents // 100,
        "enterprise_per_member": enterprise.teammate_cents // 100,
    }


def about(request):
    return render(request, "static/about.xhtml")


def contact(request):
    return render(request, "static/contact.xhtml")


def pricing(request):
    return render(request, "static/pricing.xhtml", _team_pricing_context())


def features(request):
    return render(request, "static/features.xhtml", _team_pricing_context())


def compare_feedly(request):
    # views.py: /compare/feedly was folded into /alternative/feedly, which carries the side-by-side table.
    return redirect("alt-feedly", permanent=True)


def compare_inoreader(request):
    # views.py: /compare/inoreader was folded into /alternative/inoreader in the same way.
    return redirect("alt-inoreader", permanent=True)


def compare_readwise(request):
    return render(request, "static/compare_readwise.xhtml")


def compare_the_old_reader(request):
    return render(request, "static/compare_the_old_reader.xhtml")


def alt_open_source(request):
    return render(request, "static/alt_open_source.xhtml")


def alt_self_hosted(request):
    return render(request, "static/alt_self_hosted.xhtml")


def alt_google_reader(request):
    return render(request, "static/alt_google_reader.xhtml")


def alt_feedly(request):
    return render(request, "static/alt_feedly.xhtml")


def alt_inoreader(request):
    return render(request, "static/alt_inoreader.xhtml")


def compare_feedbin(request):
    return render(request, "static/compare_feedbin.xhtml")


def feature_intelligence_training(request):
    return render(request, "static/feature_intelligence_training.xhtml")


def feature_ask_ai(request):
    return render(request, "static/feature_ask_ai.xhtml")


def feature_listen(request):
    return render(request, "static/feature_listen.xhtml")


def feature_web_feeds(request):
    return render(request, "static/feature_web_feeds.xhtml")


def feature_newsletters(request):
    return render(request, "static/feature_newsletters.xhtml")


def feature_search(request):
    return render(request, "static/feature_search.xhtml")


def feature_archive(request):
    return render(request, "static/feature_archive.xhtml")


def feature_saved_stories(request):
    return render(request, "static/feature_saved_stories.xhtml")


def feature_native_apps(request):
    return render(request, "static/feature_native_apps.xhtml")


def feature_mcp(request):
    return render(request, "static/feature_mcp.xhtml")


def feature_cli(request):
    return render(request, "static/feature_cli.xhtml")


def feature_mcp_cli_redirect(request):
    return redirect("feature-mcp", permanent=True)


def feature_story_clustering(request):
    return render(request, "static/feature_story_clustering.xhtml")


def feature_daily_briefing(request):
    return render(request, "static/feature_daily_briefing.xhtml")


def feature_discover(request):
    return render(request, "static/feature_discover.xhtml")


def feature_youtube(request):
    return render(request, "static/feature_youtube.xhtml")


def feature_import(request):
    return render(request, "static/feature_import.xhtml")


def feature_reorganize(request):
    return render(request, "static/feature_reorganize.xhtml")


def feature_reddit_and_x(request):
    return render(request, "static/feature_reddit_and_x.xhtml")


def feature_team(request):
    return render(request, "static/feature_team.xhtml", _team_pricing_context())


def what_is_rss(request):
    return render(request, "static/what_is_rss.xhtml")


def best_rss_reader(request):
    return render(request, "static/best_rss_reader.xhtml")


def alt_flipboard_google_news(request):
    return render(request, "static/alt_flipboard_google_news.xhtml")


def compare_rss_readers(request):
    return render(request, "static/compare_rss_readers.xhtml")


def web_windows_linux(request):
    return render(request, "static/web_windows_linux.xhtml")


def llms_txt(request):
    from apps.static.llms import render_llms_txt

    response = HttpResponse(render_llms_txt(), content_type="text/plain; charset=utf-8")
    response["Cache-Control"] = "public, max-age=3600"
    return response


def llms_full_txt(request):
    from apps.static.llms import render_llms_full_txt

    response = HttpResponse(render_llms_full_txt(), content_type="text/plain; charset=utf-8")
    response["Cache-Control"] = "public, max-age=3600"
    return response


def integrations(request):
    return render(request, "static/integrations.xhtml")


def pricing_premium(request):
    return render(request, "static/pricing_premium.xhtml", {"current_plan": "premium"})


def pricing_archive(request):
    return render(request, "static/pricing_archive.xhtml", {"current_plan": "archive"})


def pricing_pro(request):
    return render(request, "static/pricing_pro.xhtml", {"current_plan": "pro"})


def _build_faq_json_ld(data):
    """Build FAQPage JSON-LD from faq.yml for server-rendered SEO markup in apps/static/views.py."""
    main_entity = []
    for section in data.get("sections", []):
        for item in section.get("items", []):
            question = (item.get("question") or "").strip()
            answer_text = re.sub(r"\s+", " ", html.unescape(strip_tags(item.get("answer") or ""))).strip()
            if not question or not answer_text:
                continue
            main_entity.append(
                {
                    "@type": "Question",
                    "name": question,
                    "acceptedAnswer": {
                        "@type": "Answer",
                        "text": answer_text,
                    },
                }
            )
    payload = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": main_entity,
    }
    return json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")


def faq(request):
    data, json_ld = _load_faq_bundle()
    return render(
        request,
        "static/faq.xhtml",
        {
            "faq_data": data,
            "faq_json_ld": json_ld,
        },
    )


_faq_bundle_cache = None


def _load_faq_bundle():
    # Cache the parsed YAML and prebuilt JSON-LD in process memory. When DEBUG is True
    # we always reload so local edits to faq.yml show up on refresh.
    global _faq_bundle_cache
    if _faq_bundle_cache is not None and not settings.DEBUG:
        return _faq_bundle_cache
    filename = os.path.join(settings.TEMPLATES[0]["DIRS"][0], "static", "faq.yml")
    with open(filename) as fh:
        data = yaml.safe_load(fh)
    _faq_bundle_cache = (data, _build_faq_json_ld(data))
    return _faq_bundle_cache


def _load_faq_data():
    return _load_faq_bundle()[0]


def faq_data(request):
    return JsonResponse(_load_faq_data())


def api(request):
    filename = settings.TEMPLATES[0]["DIRS"][0] + "/static/api.yml"
    with open(filename) as fh:
        data = yaml.safe_load(fh)

    return render(request, "static/api.xhtml", {"data": data})


def press(request):
    return render(request, "static/press.xhtml")


def privacy(request):
    return render(request, "static/privacy.xhtml")


def tos(request):
    return render(request, "static/tos.xhtml")


def webmanifest(request):
    """The web app manifest (templates/base.html links it), which lets a browser add NewsBlur to a Home Screen or
    install it, as an iPhone or iPad must before Safari gives it Web Push. Its icons are the site's own app icons
    under media/img."""
    with open(settings.MEDIA_ROOT + "/extensions/edge/manifest.json") as manifest:
        return HttpResponse(manifest.read(), content_type="application/manifest+json")


def apple_app_site_assoc(request):
    return render(request, "static/apple_app_site_assoc.xhtml", content_type="application/json")


def apple_developer_merchantid(request):
    return render(request, "static/apple_developer_merchantid.xhtml")


def assetlinks(request):
    return render(request, "static/assetlinks.json", content_type="application/json")


def feedback(request):
    return render(request, "static/feedback.xhtml")


def firefox(request):
    filename = settings.MEDIA_ROOT + "/extensions/firefox/manifest.json"
    manifest = open(filename).read()

    return HttpResponse(manifest, content_type="application/x-web-app-manifest+json")


def ios(request):
    return render(request, "static/ios.xhtml")


def mac(request):
    return render(request, "static/mac.xhtml")


def android(request):
    return render(request, "static/android.xhtml")


def ios_download(request):
    return render(request, "static/ios_download.xhtml")


def ios_plist(request):
    filename = os.path.join(settings.NEWSBLUR_DIR, "clients/ios/NewsBlur.plist")
    manifest = open(filename).read()

    logging.user(request, "~SK~FR~BBDownloading NewsBlur.plist...")
    return HttpResponse(manifest, content_type="text/xml")


def ios_ipa(request):
    filename = os.path.join(settings.NEWSBLUR_DIR, "clients/ios/NewsBlur.ipa")
    manifest = open(filename).read()

    logging.user(request, "~SK~FR~BBDownloading NewsBlur.ipa...")
    return HttpResponse(manifest, content_type="application/octet-stream")


def haproxy_check(request):
    return HttpResponse("OK")


def postgres_check(request):
    feed = Feed.objects.latest("pk").pk
    if feed:
        return HttpResponse(str(feed))
    assert False, "Cannot read from postgres database"


def mongo_check(request):
    stories = MStory.objects.count()
    if stories:
        return HttpResponse(str(stories))
    assert False, "Cannot read from mongo database"


def elasticsearch_check(request):
    client = SearchFeed.ES()
    if client.indices.exists_index(SearchFeed.index_name()):
        return HttpResponse(SearchFeed.index_name())
    assert False, "Cannot read from elasticsearch database"


def redis_check(request):
    pool = request.GET["pool"]
    if pool == "main":
        r = redis.Redis(connection_pool=settings.REDIS_POOL)
    elif pool == "story":
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    elif pool == "sessions":
        r = redis.Redis(connection_pool=settings.REDIS_SESSION_POOL)

    key = r.randomkey()
    if key:
        return HttpResponse(str(key))
    assert False, "Cannot read from redis-%s database" % pool


def health_check(request):
    return HttpResponse("OK")
