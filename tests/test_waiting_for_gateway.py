"""A gateway that has just come up is not a failure.

The gateway creates the database when it is used for the first time. Between
bringing the stack up and registering the first connection, the file simply does
not exist — and that is the normal state of someone who has just installed, not
an error.

Reporting it as a failure painted the dashboard red in the first minute of use,
with an `ERROR: db_not_found` in the scheduler history. The side effect is worse
than the scare: it teaches the operator to ignore the error indicator, which is
precisely the one that needs to go on meaning something when something really
breaks.
"""

import os
import tempfile
import unittest

from nine_rtksync.daemon import SyncEngine
from nine_rtksync.config import Settings


class TestMissingDbIsNotAFailure(unittest.TestCase):
    def cycle_without_db(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "not-created-yet.sqlite")
        self.assertFalse(os.path.exists(path))
        engine = SyncEngine(Settings(db_path=path, enable_web=False, validate_credentials=False))
        return engine.sync_all()

    def test_a_brand_new_gateway_is_not_reported_as_a_failure(self):
        digest = self.cycle_without_db()
        self.assertTrue(
            digest.get("success"),
            "a database that does not exist yet is the normal state of a freshly started stack",
        )

    def test_it_says_it_is_waiting_rather_than_staying_silent(self):
        # Silence would be worse than the error: the operator needs to know WHY the
        # dashboard is empty.
        self.assertTrue(self.cycle_without_db().get("waiting_for_gateway"))

    def test_the_summary_still_has_the_shape_the_panel_expects(self):
        # The dashboard reads these fields without checking that they exist; missing any
        # of them would trade the friendly notice for a KeyError during rendering.
        digest = self.cycle_without_db()
        for field_name in ("total_connections", "refreshed", "details", "timestamp"):
            self.assertIn(field_name, digest)


if __name__ == "__main__":
    unittest.main()
