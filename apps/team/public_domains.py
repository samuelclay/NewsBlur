"""The domains no team may ever add or verify for single sign-on (apps/team/sso_domains.py clean_domain): the common
free and personal mail providers, where everyone has an address and nobody owns the domain, and NewsBlur's own
domains, newsblur.com and every name below it (which holds every domain the site receives mail on, such as the
newsletter addresses of apps/newsletters), plus the hosts of the settings below for an install served elsewhere."""

import ipaddress
import urllib.parse

from django.conf import settings

# public_domains.py: a domain is refused when it is one of these exactly. A name below one of them (eu.gmail.com) is
# not a mail provider's, so it is left to the DNS record to prove.
PUBLIC_MAIL_DOMAINS = frozenset(
    {
        "gmail.com",
        "googlemail.com",
        "outlook.com",
        "hotmail.com",
        "hotmail.co.uk",
        "hotmail.fr",
        "hotmail.de",
        "hotmail.it",
        "hotmail.es",
        "hotmail.nl",
        "hotmail.be",
        "hotmail.ca",
        "hotmail.se",
        "hotmail.co.jp",
        "hotmail.com.au",
        "hotmail.com.br",
        "hotmail.com.ar",
        "hotmail.com.mx",
        "live.com",
        "msn.com",
        "yahoo.com",
        "yahoo.co.uk",
        "yahoo.fr",
        "yahoo.de",
        "yahoo.it",
        "yahoo.es",
        "yahoo.ca",
        "yahoo.ie",
        "yahoo.se",
        "yahoo.in",
        "yahoo.co.in",
        "yahoo.co.jp",
        "yahoo.co.nz",
        "yahoo.com.au",
        "yahoo.com.br",
        "yahoo.com.ar",
        "yahoo.com.mx",
        "yahoo.com.sg",
        "yahoo.com.hk",
        "ymail.com",
        "icloud.com",
        "me.com",
        "mac.com",
        "aol.com",
        "proton.me",
        "protonmail.com",
        "pm.me",
        "gmx.com",
        "gmx.de",
        "gmx.net",
        "mail.com",
        "yandex.com",
        "yandex.ru",
        "zoho.com",
        "fastmail.com",
        "hey.com",
        "qq.com",
        "163.com",
        "126.com",
        "naver.com",
        "web.de",
        "t-online.de",
        "orange.fr",
        "free.fr",
        "libero.it",
        "seznam.cz",
        "rediffmail.com",
    }
)

NEWSBLUR_DOMAIN = "newsblur.com"
# public_domains.py: settings in newsblur_web/settings.py naming a host NewsBlur serves from or an address it sends
# and receives mail at. Each one's host, and every name below it, is NewsBlur's.
OWN_HOST_SETTINGS = ("NEWSBLUR_URL", "IMAGES_URL", "PUSH_DOMAIN", "SESSION_COOKIE_DOMAIN")
OWN_ADDRESS_SETTINGS = ("HELLO_EMAIL", "SERVER_EMAIL")

PUBLIC = "public"
NEWSBLUR = "newsblur"


def never_claimable(domain):
    """PUBLIC for a mail provider's domain, NEWSBLUR for one of NewsBlur's own or a name below one, or None. domain is
    already cleaned: lowercase, IDNA encoded, without a trailing dot."""
    if domain in PUBLIC_MAIL_DOMAINS:
        return PUBLIC
    if any(domain == own or domain.endswith("." + own) for own in own_domains()):
        return NEWSBLUR
    return None


def own_domains():
    """newsblur.com and the hosts named by OWN_HOST_SETTINGS and OWN_ADDRESS_SETTINGS, without a leading www."""
    domains = {NEWSBLUR_DOMAIN}
    values = [getattr(settings, name, None) or "" for name in OWN_HOST_SETTINGS]
    values += [(getattr(settings, name, None) or "").rpartition("@")[2] for name in OWN_ADDRESS_SETTINGS]
    for value in values:
        host = urllib.parse.urlsplit(value).hostname if "://" in value else value
        host = (host or "").lower().strip(".")
        if host.startswith("www."):
            host = host[len("www.") :]
        # public_domains.py: a host given as an address alone (a self-hosted install) is no domain anyone could add.
        if host and "." in host and not _is_ip_address(host):
            domains.add(host)
    return domains


def _is_ip_address(host):
    try:
        ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    return True
