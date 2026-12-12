import unittest

import badges


class BadgeRulesTests(unittest.TestCase):
    def test_keys_unique_and_sorted_by_threshold(self):
        keys = [b["key"] for b in badges.BADGES]
        self.assertEqual(len(keys), len(set(keys)))
        for kind in ("lessons", "hours"):
            ns = [b["n"] for b in badges.BADGES if b["kind"] == kind]
            self.assertEqual(ns, sorted(ns))

    def test_reached(self):
        self.assertEqual(badges.reached(0, 0), [])
        self.assertEqual(badges.reached(3, 0), ["lessons-1", "lessons-3"])
        self.assertIn("hours-1", badges.reached(0, 3600))
        self.assertNotIn("hours-1", badges.reached(0, 3599))

    def test_fmt_time(self):
        self.assertEqual(badges.fmt_time(0), "0 min")
        self.assertEqual(badges.fmt_time(30), "Under a minute")
        self.assertEqual(badges.fmt_time(12 * 60), "12 min")
        self.assertEqual(badges.fmt_time(3600), "1 h")
        self.assertEqual(badges.fmt_time(4800), "1 h 20 min")

    def test_next_badge_is_the_closest_unearned(self):
        b, frac, text = badges.next_badge(2, 0, {"lessons-1"})
        self.assertEqual(b["key"], "lessons-3")
        self.assertAlmostEqual(frac, 2 / 3)
        self.assertEqual(text, "2 of 3 lessons")
        self.assertIsNone(badges.next_badge(99, 10**7, {x["key"] for x in badges.BADGES}))


if __name__ == "__main__":
    unittest.main()
