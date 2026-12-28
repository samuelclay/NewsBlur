from django.conf import settings
from django.test.runner import DiscoverRunner
from django.test.utils import setup_databases
from mongoengine.connection import disconnect_all

from utils.test_mongo import configure_test_mongo_connection


class TestRunner(DiscoverRunner):
    def setup_databases(self, **kwargs):
        # newsblur_web/test_settings.py names the Mongo test database (newsblur_web/test_databases.py).
        db_name = configure_test_mongo_connection(settings)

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

        try:
            Site.objects.get_or_create(
                pk=settings.SITE_ID, defaults={"domain": "testserver", "name": "Test Server"}
            )
        except Exception:
            # Site may already exist from fixtures or previous test runs
            pass

        return result

    def teardown_databases(self, old_config, **kwargs):
        import pymongo
        from django.conf import settings

        # Disconnect mongoengine test alias
        try:
            disconnect_all()
        except Exception:
            pass

        # Mongo test data is not rolled back between tests, so it is dropped after every run, kept or not.
        mongo_config = dict(getattr(settings, "MONGO_DB", {}))
        db_name = mongo_config.pop("name", getattr(settings, "MONGO_DB_NAME", "newsblur_test"))
        host = mongo_config.get("host", "127.0.0.1:27017")
        conn = pymongo.MongoClient(host)
        try:
            conn.drop_database(db_name)
            print("Dropping test-database: %s" % db_name)
        finally:
            conn.close()

        return super(TestRunner, self).teardown_databases(old_config, **kwargs)


# class TestCase(TransactionTestCase):
#     def _fixture_setup(self):
#         pass
