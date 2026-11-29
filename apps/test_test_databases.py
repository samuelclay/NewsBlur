"""Test runs keep their test databases, and each worktree has a pair of its own (apps/test_test_databases.py).

Dropping and recreating a test database is slow on a bind mounted data directory, so runs pass `--keepdb`
and utils/testrunner.py must hand that on to Django's database setup. Several worktrees share one database
server, so newsblur_web/test_databases.py gives each worktree its own Postgres and Mongo test databases, and
the main checkout and CI keep the shared names.
"""

import io
import os
from contextlib import redirect_stdout
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from newsblur_web import test_databases
from utils import testrunner

# apps/test_test_databases.py: two worktree names that differ only after Postgres's 63 byte cut.
LONG_WORKTREE_NAME = "premium-team-billing-and-shared-allowances-for-every-plan"


class Test_TestDatabaseNames(SimpleTestCase):
    def names_for(self, worktree):
        with patch.dict(os.environ, {"NEWSBLUR_WORKTREE": worktree}):
            return test_databases.database_names()

    def test_each_worktree_tests_against_databases_of_its_own(self):
        worktrees = [
            "search-by-phrase",
            "forum-13982-hide-text",
            f"{LONG_WORKTREE_NAME}-web",
            f"{LONG_WORKTREE_NAME}-ios",
        ]
        names = [self.names_for(worktree) for worktree in worktrees] + [self.names_for("")]

        self.assertEqual(len({postgres_name for postgres_name, _ in names}), len(names))
        self.assertEqual(len({mongo_name for _, mongo_name in names}), len(names))
        for postgres_name, mongo_name in names:
            # Postgres cuts longer identifiers, and a longer Mongo name overflows the longest index name in
            # apps/notifications/models.py.
            self.assertRegex(postgres_name, r"^[a-z0-9_]{1,63}$")
            self.assertLessEqual(len(mongo_name), 7)

    def test_outside_a_worktree_runs_use_the_shared_names(self):
        with patch.dict(os.environ):
            os.environ.pop("NEWSBLUR_WORKTREE", None)
            unset = test_databases.database_names()

        self.assertEqual(unset, ("test_newsblur", "nb_test"))
        self.assertEqual(self.names_for(""), ("test_newsblur", "nb_test"))


class Test_TestRunnerKeepdb(TestCase):
    def test_a_kept_database_is_neither_destroyed_nor_created_again(self):
        runner = testrunner.TestRunner(keepdb=True, verbosity=0, interactive=False)

        # Django's setup is replaced so nothing is created, and connect and disconnect so this suite's own
        # Mongo connection stays as it is.
        with patch("utils.testrunner.setup_databases") as django_setup, patch(
            "utils.testrunner.connect"
        ), patch("utils.testrunner.disconnect"), redirect_stdout(io.StringIO()):
            runner.setup_databases(aliases={"default"})

        django_setup.assert_called_once()
        self.assertIs(django_setup.call_args.kwargs.get("keepdb"), True)
