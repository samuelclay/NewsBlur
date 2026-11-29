"""
Names of the Postgres and Mongo databases a Django test run uses (newsblur_web/test_databases.py).

Test runs keep their Postgres test database between runs (`--keepdb`), because dropping and recreating it is
slow on a bind mounted data directory; utils/testrunner.py drops the Mongo one at the end of every run. Several
git worktrees share one database server, so each worktree tests against databases of its own: two worktrees
testing at once never drop each other's database, and a kept database never carries one branch's migrations
into another branch's run. Worktree containers set
NEWSBLUR_WORKTREE to the worktree's directory name (docker/compose/worktree.yml.j2). Without it, in the main
checkout and in CI, the names are the shared ones. Redis and Elasticsearch are not covered: every checkout
still shares those.

newsblur_web/test_settings.py sets both names from here, and `make test-reset` and `make test-prune` read them.
This module imports nothing from Django so the Makefile can call it without settings.
"""

import hashlib
import os
import re

SHARED_POSTGRES_NAME = "test_newsblur"
SHARED_MONGO_NAME = "nb_test"

# Postgres cuts identifiers longer than 63 bytes.
POSTGRES_NAME_LIMIT = 63

# MongoDB 4.0 refuses an index whose full name, <database>.<collection>.$<index>, is longer than 127 bytes.
# The longest one the models define, the unique index on classifier_notifications (apps/notifications/models.py),
# takes 116 bytes after the database name, which leaves 11 bytes for a worktree's Mongo test database name.
MONGO_NAME_LIMIT = 11
MONGO_PREFIX = "test"

# A worktree's label is a digest of its whole name in lowercase letters and digits, as long as the Mongo name
# allows. Both of its databases end with it, so names that differ only in case or punctuation stay apart.
# In Postgres a double underscore comes before the label. The readable part never holds one, so the marker
# appears exactly once and a name typed by hand, such as test_newsblur_billing, never looks like a worktree's.
LABEL_ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyz"
LABEL_LENGTH = MONGO_NAME_LIMIT - len(MONGO_PREFIX)

# The shape of every Postgres name names_for_worktree() gives a worktree; `make test-prune` drops nothing else.
WORKTREE_POSTGRES_NAME = re.compile(
    rf"^{SHARED_POSTGRES_NAME}(_[a-z0-9]+(_[a-z0-9]+)*)?__[a-z0-9]{{{LABEL_LENGTH}}}$"
)


def worktree_label(worktree):
    number = int(hashlib.sha1(worktree.encode("utf-8")).hexdigest(), 16)
    label = ""
    for _ in range(LABEL_LENGTH):
        number, digit = divmod(number, len(LABEL_ALPHABET))
        label += LABEL_ALPHABET[digit]
    return label


def names_for_worktree(worktree):
    """(postgres_name, mongo_name) of a worktree's test databases, or the shared ones for no worktree."""
    if not worktree:
        return SHARED_POSTGRES_NAME, SHARED_MONGO_NAME

    label = worktree_label(worktree)

    # The readable part goes in front and is cut first, so the marker and label always fit. Every run of other
    # characters, underscores included, becomes one underscore.
    readable_room = POSTGRES_NAME_LIMIT - len(SHARED_POSTGRES_NAME) - len("_") - len("__") - len(label)
    readable = re.sub(r"[^a-z0-9]+", "_", worktree.lower()).strip("_")[:readable_room].rstrip("_")
    if readable:
        postgres_name = f"{SHARED_POSTGRES_NAME}_{readable}__{label}"
    else:
        postgres_name = f"{SHARED_POSTGRES_NAME}__{label}"

    return postgres_name, f"{MONGO_PREFIX}{label}"


def database_names():
    """(postgres_name, mongo_name) of this checkout's test databases."""
    return names_for_worktree(os.getenv("NEWSBLUR_WORKTREE", ""))


def closed_worktree_postgres_names(existing_databases, worktrees):
    """Kept Postgres test databases named for worktrees that are not in `worktrees`, for `make test-prune`.

    Databases this scheme did not name, such as the shared test_newsblur or one named by hand, are left alone.
    """
    open_names = {names_for_worktree(worktree)[0] for worktree in worktrees}
    return sorted(
        name for name in existing_databases if WORKTREE_POSTGRES_NAME.match(name) and name not in open_names
    )
