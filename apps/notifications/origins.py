"""Which requests may change where an account's notifications go (views.py device and forget_device).

A request is taken when its Origin, or with no Origin its Referer, names the host the request came to, and when it
carries neither, as a request from an app does. An Origin of "null", a header that names no host, and a page of any
other site are refused, so another site's page cannot register a device or a subscription on a reader's account, or
forget one."""

import urllib.parse

from django.http.request import split_domain_port


def from_this_site(request):
    """Whether this request comes from one of the site's own pages or from an app, as the module says."""
    sent_from = request.META.get("HTTP_ORIGIN")
    if sent_from is None:
        sent_from = request.META.get("HTTP_REFERER")
    if sent_from is None:
        return True
    try:
        sent_host = urllib.parse.urlsplit(sent_from).hostname
    except ValueError:
        return False
    if not sent_host:
        return False
    request_host, _ = split_domain_port(request.get_host())
    return sent_host == request_host.strip("[]")
