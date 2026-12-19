"""Which requests may change where an account's notifications go, or start a test of them (views.py device,
forget_device and send_test_notification).

A request is taken when its Origin, or with no Origin its Referer, names the host and the port the request came to,
and when it carries neither, as a request from an app does. A side that names no port means the default port of the
Origin's own scheme: the server may sit behind a proxy and not know its public scheme, so the request's port is never
defaulted from the scheme Django sees. When Django does know the request is secure, an Origin that is not https is
refused. An Origin of "null", a scheme other than http and https, a header that names no host, and a page of any other
site or on another port are refused, so no page but the site's own can register a device or a subscription on a
reader's account, forget one, or start a test."""

import urllib.parse

from django.http.request import split_domain_port

# origins.py: the port a side that names none means, by the Origin's scheme; no other scheme is taken.
DEFAULT_PORTS = {"http": 80, "https": 443}


def from_this_site(request):
    """Whether this request comes from one of the site's own pages or from an app, as the module says."""
    sent_from = request.META.get("HTTP_ORIGIN")
    if sent_from is None:
        sent_from = request.META.get("HTTP_REFERER")
    if sent_from is None:
        return True
    try:
        parts = urllib.parse.urlsplit(sent_from)
        sent_host, sent_port = parts.hostname, parts.port
    except ValueError:
        return False
    scheme = parts.scheme.lower()
    if scheme not in DEFAULT_PORTS or not sent_host:
        return False
    if request.is_secure() and scheme != "https":
        return False
    request_host, request_port = split_domain_port(request.get_host())
    default_port = DEFAULT_PORTS[scheme]
    request_port = int(request_port) if request_port else default_port
    return sent_host == request_host.strip("[]") and (sent_port or default_port) == request_port
