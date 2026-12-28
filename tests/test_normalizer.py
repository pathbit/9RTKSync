"""Unit tests for the normalizer.py module."""

import re
import time
import unittest

from nine_rtksync.models import to_epoch_ms
from nine_rtksync.normalizer import ms_to_iso, normalize_connection_data, parse_iso_or_str_to_ms

# The one expiry shape every gateway variant reads: what JavaScript's
# toISOString() produces (UTC, exactly three fraction digits, Z).
CANONICAL = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z$")

# 2026-09-12T15:20:22.336Z, the same instant in every shape used below.
INSTANT_MS = 1789226422336
INSTANT_TEXT = "2026-09-12T15:20:22.336Z"


class TestNormalizer(unittest.TestCase):
    def test_parse_iso_string_to_ms(self):
        # 2026-09-12T12:00:00Z in epoch ms
        iso = "2026-09-12T12:00:00Z"
        ms = parse_iso_or_str_to_ms(iso)
        self.assertIsInstance(ms, int)
        self.assertGreater(ms, 1700000000000)

    def test_parse_seconds_converts_to_ms(self):
        sec = 1789217647
        ms = parse_iso_or_str_to_ms(sec)
        self.assertEqual(ms, 1789217647000)

    def test_parse_none_or_empty(self):
        self.assertIsNone(parse_iso_or_str_to_ms(None))
        self.assertIsNone(parse_iso_or_str_to_ms(""))
        self.assertIsNone(parse_iso_or_str_to_ms("invalid-non-iso"))

    def test_normalize_leaves_zoned_iso_expires_at_untouched(self):
        # Replaces test_normalize_fixes_iso_expires_at, which pinned the
        # conversion of this very text to a number -- the shape the rewrites in
        # Go and Rust never refresh and that breaks two providers of the original.
        raw = {
            "accessToken": "tok_123",
            "refreshToken": "ref_123",
            "expiresAt": "2026-09-12T15:00:00.000Z",
        }
        modified, data, notes = normalize_connection_data(raw)
        self.assertFalse(modified)
        self.assertEqual(data["expiresAt"], "2026-09-12T15:00:00.000Z")
        self.assertEqual(notes, [])

    def test_normalize_clears_expired_rate_limit(self):
        past_ms = int(time.time() * 1000) - 60000  # 1 min ago
        raw = {
            "apiKey": "sk-test",
            "rateLimitedUntil": past_ms,
            "backoffLevel": 3,
        }
        modified, data, notes = normalize_connection_data(raw)
        self.assertTrue(modified)
        self.assertNotIn("rateLimitedUntil", data)
        self.assertEqual(data["backoffLevel"], 0)
        self.assertTrue(any("Expired rateLimitedUntil" in n for n in notes))

    def test_normalize_preserves_intact_data(self):
        # "Intact" used to mean a number in milliseconds; it now means the text
        # form, and the number is converted (see TestExpiryIsWrittenAsText).
        future_text = ms_to_iso(int(time.time() * 1000) + 3600000)
        raw = {
            "accessToken": "tok_123",
            "expiresAt": future_text,
            "testStatus": "ok",
        }
        modified, data, notes = normalize_connection_data(raw)
        self.assertFalse(modified)
        self.assertEqual(data["expiresAt"], future_text)
        self.assertEqual(len(notes), 0)


class TestANumberThatIsNotAnInstant(unittest.TestCase):
    """Infinity, NaN or an integer too large for a float never raise: they are not an instant."""

    VALUES = (10 ** 400, -(10 ** 400), float("inf"), float("-inf"), float("nan"), "inf", "-inf", "nan", "1e999", "9" * 400)

    def test_the_parser_answers_none(self):
        for value in self.VALUES:
            with self.subTest(value=str(value)[:12]):
                self.assertIsNone(parse_iso_or_str_to_ms(value))
                self.assertIsNone(to_epoch_ms(value))

    def test_a_row_holding_one_is_not_an_error(self):
        for field_name in ("expiresAt", "rateLimitedUntil", "modelLock_gemini-2.5-pro"):
            for value in (10 ** 400, "inf", float("nan")):
                with self.subTest(field_name=field_name, value=str(value)[:12]):
                    normalize_connection_data({"refreshToken": "r", field_name: value})


class TestABooleanIsNotAnInstant(unittest.TestCase):
    """True is an int in Python: read as second 1 of 1970, a lock holding it was removed as expired."""

    def test_the_parser_answers_none(self):
        for value in (True, False):
            with self.subTest(value=value):
                self.assertIsNone(parse_iso_or_str_to_ms(value))
                self.assertIsNone(to_epoch_ms(value))

    def test_a_lock_holding_one_is_left_as_stored(self):
        for field_name in ("rateLimitedUntil", "modelLock_gemini-2.5-pro"):
            with self.subTest(field_name=field_name):
                modified, data, notes = normalize_connection_data({"refreshToken": "r", field_name: True})
                self.assertFalse(modified)
                self.assertIs(data[field_name], True)
                self.assertEqual(notes, [])


class TestExpiryIsWrittenAsText(unittest.TestCase):
    """expiresAt leaves the normalizer as ISO 8601 text with milliseconds and Z.

    Measured on the gateways: the original writes and reads this text; a JSON
    number breaks two of its providers and a numeric string is not read at all;
    the rewrites in Go and Rust read ONLY RFC 3339 text with a zone.
    """

    def normalized(self, value):
        return normalize_connection_data({"accessToken": "tok_fake", "expiresAt": value})

    def test_formatter_has_the_shape_of_javascript_to_iso_string(self):
        self.assertEqual(ms_to_iso(INSTANT_MS), INSTANT_TEXT)
        # Always three fraction digits, also when they are zeros.
        self.assertEqual(ms_to_iso(1789226422000), "2026-09-12T15:20:22.000Z")
        self.assertEqual(ms_to_iso(1789226422007), "2026-09-12T15:20:22.007Z")
        self.assertEqual(ms_to_iso(0), "1970-01-01T00:00:00.000Z")

    def test_formatter_output_is_read_back_by_both_readers(self):
        for ms in (INSTANT_MS, 1789226422000, 1789226422999, 1798222088190):
            with self.subTest(ms=ms):
                text = ms_to_iso(ms)
                self.assertRegex(text, CANONICAL)
                self.assertEqual(parse_iso_or_str_to_ms(text), ms)
                self.assertEqual(to_epoch_ms(text), ms)

    def test_formatter_refuses_an_instant_without_a_four_digit_year(self):
        # Year 10000 and beyond has no RFC 3339 text; nothing may be written.
        with self.assertRaises((ValueError, OverflowError, OSError)):
            ms_to_iso(253402300800000)

    def test_text_with_t_and_zone_is_left_untouched(self):
        # Whatever the fraction digits: rewriting it would only start a
        # ping-pong with the gateway, which writes its own precision.
        for text in (
            INSTANT_TEXT,
            "2026-12-25T18:08:08.190Z",        # the original gateway
            "2026-12-25T23:15:43Z",            # the Go rewrites, no fraction
            "2026-09-12T15:20:22.3Z",
            "2026-09-12T15:20:22.336123Z",
            "2026-09-12T15:20:22.336123456Z",
            "2026-09-12T15:20:22+00:00",
            "2026-09-12T12:20:22.336-03:00",
        ):
            with self.subTest(text=text):
                modified, data, notes = self.normalized(text)
                self.assertFalse(modified)
                self.assertEqual(data["expiresAt"], text)
                self.assertEqual(notes, [])

    def test_number_in_milliseconds_becomes_text(self):
        modified, data, notes = self.normalized(INSTANT_MS)
        self.assertTrue(modified)
        self.assertEqual(data["expiresAt"], INSTANT_TEXT)
        self.assertTrue(any("normalized to ISO 8601 text" in n for n in notes))

    def test_number_in_seconds_becomes_text(self):
        modified, data, _ = self.normalized(1789226422)
        self.assertTrue(modified)
        self.assertEqual(data["expiresAt"], "2026-09-12T15:20:22.000Z")

    def test_numeric_string_becomes_text(self):
        for value, expected in (
            ("1789226422336", INSTANT_TEXT),
            ("1789226422", "2026-09-12T15:20:22.000Z"),
        ):
            with self.subTest(value=value):
                modified, data, _ = self.normalized(value)
                self.assertTrue(modified)
                self.assertEqual(data["expiresAt"], expected)

    def test_text_without_zone_is_read_as_utc_and_becomes_text(self):
        for value, expected in (
            ("2026-09-12T15:20:22", "2026-09-12T15:20:22.000Z"),
            ("2026-09-12T15:20:22.336", INSTANT_TEXT),
        ):
            with self.subTest(value=value):
                modified, data, _ = self.normalized(value)
                self.assertTrue(modified)
                self.assertEqual(data["expiresAt"], expected)

    def test_text_with_space_separator_becomes_text(self):
        for value, expected in (
            ("2026-09-12 15:20:22", "2026-09-12T15:20:22.000Z"),
            ("2026-09-12 15:20:22.336+00:00", INSTANT_TEXT),
            ("2026-09-12 12:20:22.336-03:00", INSTANT_TEXT),
        ):
            with self.subTest(value=value):
                modified, data, _ = self.normalized(value)
                self.assertTrue(modified)
                self.assertEqual(data["expiresAt"], expected)

    def test_values_that_are_not_an_instant_are_left_untouched_and_not_reported(self):
        for value in (0, -5, -1789226422336, 0.0, True, False, None, "", "0", "-5",
                      "garbage", "inf", "nan", "1e999", [], {}, [INSTANT_MS]):
            with self.subTest(value=value):
                modified, data, notes = self.normalized(value)
                self.assertFalse(modified)
                self.assertEqual(data["expiresAt"], value)
                self.assertIs(type(data["expiresAt"]), type(value))
                self.assertEqual(notes, [])

    def test_a_number_beyond_year_9999_is_left_untouched(self):
        modified, data, notes = self.normalized(253402300800000)
        self.assertFalse(modified)
        self.assertEqual(data["expiresAt"], 253402300800000)
        self.assertEqual(notes, [])

    def test_second_pass_changes_nothing(self):
        for value in (INSTANT_MS, 1789226422, "1789226422336", "2026-09-12T15:20:22",
                      "2026-09-12 15:20:22"):
            with self.subTest(value=value):
                _, data, _ = self.normalized(value)
                modified, again, notes = normalize_connection_data(data)
                self.assertFalse(modified)
                self.assertEqual(again["expiresAt"], data["expiresAt"])
                self.assertEqual(notes, [])

    def test_expires_at_derived_from_expires_in_is_text(self):
        before_ms = int(time.time() * 1000)
        modified, data, notes = normalize_connection_data({"accessToken": "tok_fake", "expiresIn": 3600})
        after_ms = int(time.time() * 1000)
        self.assertTrue(modified)
        self.assertRegex(data["expiresAt"], CANONICAL)
        self.assertGreaterEqual(to_epoch_ms(data["expiresAt"]), before_ms + 3600000)
        self.assertLessEqual(to_epoch_ms(data["expiresAt"]), after_ms + 3600000)
        self.assertTrue(any("derived from expiresIn" in n for n in notes))


if __name__ == "__main__":
    unittest.main()
