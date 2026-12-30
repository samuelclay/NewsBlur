"""Each worktree has test databases of its own, and runs keep the Postgres one (apps/test_test_databases.py).

Dropping and recreating a Postgres test database is slow on a bind mounted data directory, so runs pass
`--keepdb` and utils/testrunner.py must hand that on to Django's database setup. Several worktrees share one
database server, so newsblur_web/test_databases.py gives each worktree its own Postgres and Mongo test
databases, and the main checkout and CI keep the shared names.
"""

import io
import os
from contextlib import redirect_stdout
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase
from mongoengine.base import _document_registry

from newsblur_web import test_databases
from utils import testrunner

# apps/test_test_databases.py: two worktree names that differ only after Postgres's 63 byte cut.
LONG_WORKTREE_NAME = "premium-team-billing-and-shared-allowances-for-every-plan"

# MongoDB 4.0 refuses an index whose full name, <database>.<collection>.$<index>, is longer than this.
MONGO_INDEX_NAMESPACE_LIMIT = 127


def longest_mongo_index_after_database_name():
    """Bytes the longest index the models define needs after the database name: .<collection>.$<index>"""
    longest = 0
    for document in _document_registry.values():
        collection = document._meta.get("collection")
        if not collection or document._meta.get("abstract"):
            continue
        for spec in document._meta.get("index_specs", []):
            # pymongo names an index by joining each field and direction with underscores.
            index_name = spec.get("name") or "_".join(f"{field}_{order}" for field, order in spec["fields"])
            longest = max(longest, len(f".{collection}.${index_name}"))
    return longest


class Test_TestDatabaseNames(SimpleTestCase):
    def names_for(self, worktree):
        with patch.dict(os.environ, {"NEWSBLUR_WORKTREE": worktree}):
            return test_databases.database_names()

    def test_each_worktree_tests_against_databases_of_its_own(self):
        worktrees = [
            "search-by-phrase",
            "feed-fix",
            "feed_fix",
            "Search-Phrase",
            "search-phrase",
            "forum-370-feed-refresh",
            "forum-1084-feed-refresh",
            f"{LONG_WORKTREE_NAME}-web",
            f"{LONG_WORKTREE_NAME}-ios",
        ]
        names = [self.names_for(worktree) for worktree in worktrees] + [self.names_for("")]

        self.assertEqual(len({postgres_name for postgres_name, _ in names}), len(names))
        self.assertEqual(len({mongo_name for _, mongo_name in names}), len(names))
        for postgres_name, mongo_name in names:
            # Postgres cuts longer identifiers. Mongo database names keep to characters every platform allows.
            self.assertRegex(postgres_name, r"^[a-z0-9_]{1,63}$")
            self.assertRegex(mongo_name, r"^[a-z][a-z0-9_]*$")

    def test_every_mongo_index_fits_under_a_worktree_database_name(self):
        _, mongo_name = self.names_for(f"{LONG_WORKTREE_NAME}-web")

        self.assertLessEqual(
            len(mongo_name) + longest_mongo_index_after_database_name(), MONGO_INDEX_NAMESPACE_LIMIT
        )

    def test_outside_a_worktree_runs_use_the_shared_names(self):
        with patch.dict(os.environ):
            os.environ.pop("NEWSBLUR_WORKTREE", None)
            unset = test_databases.database_names()

        self.assertEqual(unset, ("test_newsblur", "nb_test"))
        self.assertEqual(self.names_for(""), ("test_newsblur", "nb_test"))


class Test_TestPrune(SimpleTestCase):
    def test_only_databases_of_closed_worktrees_are_pruned(self):
        open_postgres_name, _ = test_databases.names_for_worktree("feed-fix")
        closed_postgres_names = sorted(
            test_databases.names_for_worktree(worktree)[0]
            for worktree in ["forum-370-feed-refresh", f"{LONG_WORKTREE_NAME}-ios", "___"]
        )
        named_by_hand = [
            "test_newsblur",
            "test_newsblur_core",
            "test_newsblur_billing",
            "test_newsblur_staging",
            "test_newsblur_feed_archive",
            "newsblur",
        ]

        pruned = test_databases.closed_worktree_postgres_names(
            [open_postgres_name, *closed_postgres_names, *named_by_hand], ["feed-fix", "search-phrase"]
        )

        self.assertEqual(pruned, closed_postgres_names)


class Test_TestRunnerKeepdb(TestCase):
    def test_a_kept_database_is_neither_destroyed_nor_created_again(self):
        runner = testrunner.TestRunner(keepdb=True, verbosity=0, interactive=False)

        # Django's setup is replaced so nothing is created, and configure_test_mongo_connection
        # so this suite's own Mongo connection stays as it is.
        with (
            patch("utils.testrunner.setup_databases") as django_setup,
            patch("utils.testrunner.configure_test_mongo_connection", return_value="test_mongo"),
            redirect_stdout(io.StringIO()),
        ):
            runner.setup_databases(aliases={"default"})

        django_setup.assert_called_once()
        self.assertIs(django_setup.call_args.kwargs.get("keepdb"), True)
