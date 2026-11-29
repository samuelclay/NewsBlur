"""
Names of the Postgres and Mongo databases a Django test run uses (newsblur_web/test_databases.py).

Test runs keep their test databases between runs (`--keepdb`), because dropping and recreating a test
database is slow on a bind mounted data directory. Several git worktrees share one database server, so each
worktree tests against databases of its own: two worktrees testing at once never drop each other's database,
and a kept database never carries one branch's migrations into another branch's run. Worktree containers set
NEWSBLUR_WORKTREE to the worktree's directory name (docker/compose/worktree.yml.j2). Without it, in the main
checkout and in CI, the names are the shared ones.

newsblur_web/test_settings.py sets both names from here, and `make test-reset` reads them to drop this
checkout's pair. This module imports nothing from Django so the Makefile can call it without settings.
"""

import hashlib
import os
import re

SHARED_POSTGRES_NAME = "test_newsblur"
SHARED_MONGO_NAME = "nb_test"

# Postgres cuts identifiers longer than 63 bytes.
POSTGRES_NAME_LIMIT = 63


def database_names():
    """(postgres_name, mongo_name) of this checkout's test databases."""
    worktree = os.getenv("NEWSBLUR_WORKTREE", "")
    if not worktree:
        return SHARED_POSTGRES_NAME, SHARED_MONGO_NAME

    digest = hashlib.sha1(worktree.encode("utf-8")).hexdigest()

    readable = re.sub(r"[^a-z0-9_]+", "_", worktree.lower()).strip("_") or digest[:8]
    postgres_name = f"{SHARED_POSTGRES_NAME}_{readable}"
    if len(postgres_name) > POSTGRES_NAME_LIMIT:
        # Keep the start readable and end with a hash of the whole worktree name, so two long names that
        # differ only after the cut still get different databases.
        hash_suffix = f"_{digest[:8]}"
        postgres_name = postgres_name[: POSTGRES_NAME_LIMIT - len(hash_suffix)] + hash_suffix

    # MongoDB 4.0 caps a full index name (<database>.<collection>.$<index>) at 127 bytes, and the longest one
    # the tests create, the unique index on classifier_notifications (apps/notifications/models.py), takes
    # 116 bytes before the database name. Worktree names stay as short as the shared seven character name.
    mongo_name = f"nb{digest[:5]}"
    return postgres_name, mongo_name
