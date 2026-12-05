import os

from django.conf import settings
from django.test.runner import DiscoverRunner
from django.test.utils import setup_databases
from mongoengine.connection import connect, disconnect


class TestRunner(DiscoverRunner):
    def setup_databases(self, **kwargs):
        # newsblur_web/test_settings.py names the Mongo test database (newsblur_web/test_databases.py).
        db_name = settings.MONGO_DB["name"]
        disconnect()

        # Use Docker MongoDB settings when in Docker environment
        if os.getenv("DOCKERBUILD"):
            connect(db_name, host="newsblur_db_mongo", port=29019, connect=False)
        else:
            connect(db_name, host="127.0.0.1", port=27017, connect=False)

        print("Creating test-database: " + db_name)

        # Pass keepdb, debug_sql and parallel on as DiscoverRunner.setup_databases does. run_tests hands this
        # method only the aliases, so without them a run started with --keepdb would destroy and create its
        # existing Postgres test database again here.
        result = setup_databases(
            self.verbosity,
            self.interactive,
            keepdb=self.keepdb,
            debug_sql=self.debug_sql,
            parallel=self.parallel,
            **kwargs,
        )

        # Ensure Site exists for subdomain middleware
        from django.contrib.sites.models import Site

        Site.objects.update_or_create(
            pk=settings.SITE_ID, defaults={"domain": "testserver", "name": "Test Server"}
        )

        return result

    def teardown_databases(self, old_config, **kwargs):
        import pymongo

        # Use Docker MongoDB settings when in Docker environment
        if os.getenv("DOCKERBUILD"):
            conn = pymongo.MongoClient("newsblur_db_mongo", 29019)
        else:
            conn = pymongo.MongoClient("127.0.0.1", 27017)

        # Mongo test data is not rolled back between tests, so it is dropped after every run, kept or not.
        db_name = settings.MONGO_DB["name"]
        conn.drop_database(db_name)
        print("Dropping test-database: %s" % db_name)
        return super(TestRunner, self).teardown_databases(old_config, **kwargs)


# class TestCase(TransactionTestCase):
#     def _fixture_setup(self):
#         pass
