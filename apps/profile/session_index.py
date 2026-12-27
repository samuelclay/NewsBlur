"""A list of each account's sessions, kept on the session server as people sign in and out, so that every session of
one account can be ended at once (end_sessions).

For each account a Redis hash, `usersessions:<user id>`, in the session store's own database (SESSION_REDIS and
REDIS_SESSION_POOL in newsblur_web/settings.py): one field for each session, named by the session's key, holding
`<method>|<unix time signed in>|<team id or empty>`. It is written when Django signs someone in (user_logged_in) and
when they sign out (user_logged_out), and read only by end_sessions, so a request that is already signed in pays
nothing for it. Sessions made before this list existed are not in it.

Every door that signs a person in does it through sign_in, naming how: `password`, `signup`, `apple`, `google`,
`autologin`, `staff`, or `sso` with the team's id (apps/team/sso_signin.py). Django's login called any other way is
listed as `other`.
"""

import time
from importlib import import_module

import redis
from django.conf import settings
from django.contrib.auth import SESSION_KEY, login

from utils import log as logging

MODEL_BACKEND = "django.contrib.auth.backends.ModelBackend"
UNNAMED_METHOD = "other"


def list_key(user_id):
    return "usersessions:%s" % user_id


def session_server():
    """The session store's Redis database (REDIS_SESSION_POOL in newsblur_web/settings.py), where the sessions this
    list names are kept."""
    return redis.Redis(connection_pool=settings.REDIS_SESSION_POOL)


class SignInRefused(Exception):
    """sign_in was asked to sign in an account its team requires to sign in through its own provider, by another way
    (apps/team/sso_policy.py sign_in_refusal). Every door asks that rule itself first and answers with its own
    sentence, so this is raised only for a door that didn't ask: the request fails and no session is made."""

    def __init__(self, refusal):
        super().__init__(refusal.reason)
        self.refusal = refusal


def sign_in(request, user, method, team_id=None):
    """Signs `user` in on this request with Django's login, noting how for the list (list_signed_in_session).

    Before anything, the account's team's Require single sign-on is asked (apps/team/sso_policy.py
    sign_in_refusal): a covered teammate is never signed in by a method it refuses, whichever door asked, and
    SignInRefused is raised with nothing changed.

    Also notes the account this browser was signed in as, if any: Django's login replaces that session with a new one
    when it signs in someone else, and the field naming the old one goes with it."""
    # session_index.py: apps/team/sso_policy.py imports apps.team.models, which imports this app's models.
    from apps.team import auth_security
    from apps.team.sso_policy import sign_in_refusal

    refusal = sign_in_refusal(user, method, team_id)
    if refusal is not None:
        logging.info(
            " ***> ~FRSign in refused for user %s by %s: team %s requires single sign-on"
            % (user.pk, method, refusal.team.pk)
        )
        raise SignInRefused(refusal)
    sec_refusal = auth_security.check_sign_in_security(user, request=request, method=method)
    if sec_refusal is not None:
        logging.info(" ***> ~FRSign in refused for user %s by %s: %s" % (user.pk, method, sec_refusal.reason))
        raise SignInRefused(sec_refusal)
    request.nb_sign_in = dict(
        method=method,
        team_id=team_id,
        replaced_user_id=request.session.get(SESSION_KEY),
        replaced_key=request.session.session_key,
    )
    login(request, user, backend=MODEL_BACKEND)
    auth_security.record_successful_sign_in(request, user, method)


def list_signed_in_session(sender, request, user, **kwargs):
    """user_logged_in: lists the session under the key its cookie carries after this response, in one round trip.

    Django's login leaves a browser that was signed in as someone else without a session key until the response
    saves it, so the session is saved first to have its key now. If the session server can't be written, the person
    is still signed in: the failure is logged, and the session is not listed."""
    if request is None or user is None or user.pk is None:
        return
    note = getattr(request, "nb_sign_in", {})
    try:
        if not request.session.session_key:
            request.session.save()
        session_key = request.session.session_key
        made = "%s|%d|%s" % (
            note.get("method", UNNAMED_METHOD),
            int(time.time()),
            note.get("team_id") or "",
        )
        pipeline = session_server().pipeline(transaction=False)
        pipeline.hset(list_key(user.pk), session_key, made)
        # session_index.py: the list lasts as long as a session made now would, so an account that never signs in
        # again loses its list when its last session ends.
        pipeline.expire(list_key(user.pk), settings.SESSION_COOKIE_AGE)
        replaced_key = note.get("replaced_key")
        if note.get("replaced_user_id") and replaced_key and replaced_key != session_key:
            pipeline.hdel(list_key(note["replaced_user_id"]), replaced_key)
        pipeline.execute()
    except redis.RedisError as error:
        logging.info(
            " ***> ~FRSession not listed at sign in for user %s: %s" % (user.pk, error.__class__.__name__)
        )


def unlist_signed_out_session(sender, request, user, **kwargs):
    """user_logged_out: the session being ended leaves its account's list, in one round trip. Sent before Django
    clears the session, so its key is still the one listed."""
    if request is None or user is None or user.pk is None:
        return
    session_key = request.session.session_key
    if not session_key:
        return
    try:
        session_server().hdel(list_key(user.pk), session_key)
    except redis.RedisError as error:
        logging.info(
            " ***> ~FRSession not unlisted at sign out for user %s: %s" % (user.pk, error.__class__.__name__)
        )


def listed_sessions(user_id, server=None):
    """{session key: {"method", "signed_in" (unix time), "team_id" (or None)}} for each session listed for the
    account."""
    return read_listing((server or session_server()).hgetall(list_key(user_id)))


def read_listing(fields):
    """An account's list as HGETALL of list_key answers it, read as listed_sessions answers it, for a caller that read
    many accounts' lists in one round trip (apps/team/sso_sessions.py end_long_sessions)."""
    listed = {}
    for session_key, made in fields.items():
        method, signed_in, team_id = (made.split("|") + ["", "", ""])[:3]
        listed[session_key] = dict(
            method=method,
            signed_in=int(signed_in) if signed_in.isdigit() else None,
            team_id=int(team_id) if team_id.isdigit() else None,
        )
    return listed


def end_sessions(user_id, keep=None, methods=None, except_methods=None, signed_in_before=None):
    """Ends the sessions listed for the account: each one's stored data is deleted, so the next request carrying its
    cookie (a browser's, or an app's) is signed out, and its field leaves the list. Returns how many it ended.

    keep: a session key to leave signed in. methods: end only the sessions made by these methods. except_methods: end
    only the sessions NOT made by these methods (`except_methods=("sso",)` is every session single sign-on didn't
    make). signed_in_before: a Unix time; end only the sessions signed in before it, so a session made after it stays
    (the list keeps whole seconds, so one made in that same second counts as before it, and one whose time can't be
    read counts as older than any time). A field whose session is already gone is dropped wherever it is met, kept or
    not.

    Three round trips at most, whatever the number of sessions: the list, then one pipeline that ends sessions and
    asks after the ones spared, then one that drops the fields of spared sessions found gone."""
    server = session_server()
    listed = listed_sessions(user_id, server)
    if not listed:
        return 0
    ending = [
        session_key
        for session_key, made in listed.items()
        if session_key != keep
        and (methods is None or made["method"] in methods)
        and (except_methods is None or made["method"] not in except_methods)
        and (signed_in_before is None or made["signed_in"] is None or made["signed_in"] < signed_in_before)
    ]
    spared = [session_key for session_key in listed if session_key not in ending]
    store = import_module(settings.SESSION_ENGINE).SessionStore()

    pipeline = server.pipeline(transaction=False)
    for session_key in ending:
        pipeline.delete(store.get_real_stored_key(session_key))
    if ending:
        pipeline.hdel(list_key(user_id), *ending)
    for session_key in spared:
        pipeline.exists(store.get_real_stored_key(session_key))
    results = pipeline.execute()

    ended = sum(results[: len(ending)])
    still_there = results[len(ending) + (1 if ending else 0) :]
    gone = [session_key for session_key, exists in zip(spared, still_there) if not exists]
    if gone:
        server.hdel(list_key(user_id), *gone)
    if ending:
        logging.info(" ---> ~FMEnded %s sessions of user %s" % (ended, user_id))
    return ended
