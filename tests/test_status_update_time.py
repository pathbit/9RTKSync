"""The status API says when each connection last changed."""

import unittest

from nine_rtksync.models import ConnectionRecord


class UpdateTime(unittest.TestCase):
    def test_the_row_time_reaches_the_record(self):
        record = ConnectionRecord.from_row(
            {"id": "a", "provider": "x", "updatedAt": "2026-12-26T10:00:00.000Z"})

        self.assertEqual(record.updated_at, "2026-12-26T10:00:00.000Z")


if __name__ == "__main__":
    unittest.main()
