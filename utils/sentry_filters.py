from sentry_sdk.utils import iter_event_frames


def scrub_feed_credentials(event, hint):
    # utils/sentry_filters.py: Sentry reads POST fields independently of Django's
    # sensitive_post_parameters. A worker can also hold credentials in its callers' locals.
    request = event.get("request") or {}
    url = (request.get("url") or "").partition("?")[0]
    data = request.get("data")
    if "/discover/feed_directory" in url:
        # utils/sentry_filters.py: WSGI captures the original query and headers
        # before the directory middleware can remove the access token.
        event["request"] = {"method": request.get("method"), "url": url}
    elif "/reader/add_url" in url or (isinstance(data, dict) and "feed_auth_type" in data):
        request.pop("data", None)
    elif not any(frame.get("module") == "apps.reader.feed_auth" for frame in iter_event_frames(event)):
        return event

    for frame in iter_event_frames(event):
        frame.pop("vars", None)
    return event
