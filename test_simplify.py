"""Run: python -m unittest -v   (from the eduable folder)"""
import unittest

from simplify import KEEP_TERMS, readability, simplify, split_sentences

SAMPLE = (
    "Photosynthesis is the process by which green plants convert light energy "
    "into chemical energy, using chlorophyll to transform carbon dioxide and "
    "water into glucose and oxygen."
)


CLEAN_SPLIT = "The sun heats the oceans every single day, and the warm water rises into the sky as vapour."


class SimplifyTests(unittest.TestCase):
    def test_keeps_subject_terms(self):
        out = simplify(SAMPLE, 5)["simplified"].lower()
        self.assertIn("photosynthesis", out)
        for term in KEEP_TERMS:
            if term in SAMPLE.lower():
                self.assertIn(term, out)

    def test_replaces_hard_words(self):
        out = simplify(SAMPLE, 5)["simplified"].lower()
        self.assertNotIn("convert", out)
        self.assertNotIn("glucose", out)

    def test_never_leaves_fragments(self):
        # the bug we shipped first: sentences cut into 1-3 word fragments
        for text in (SAMPLE, CLEAN_SPLIT, "Rain falls, and rivers fill, but lakes stay low."):
            for s in split_sentences(simplify(text, 5)["simplified"]):
                self.assertGreaterEqual(len(s.split()), 4, f"fragment: {s!r}")
                self.assertTrue(s.endswith("."))

    def test_keeps_process_by_which_intact(self):
        self.assertIn("process by which", simplify(SAMPLE, 5)["simplified"])

    def test_unsplittable_long_sentence_is_flagged_not_cut(self):
        res = simplify(SAMPLE, 5)
        self.assertEqual(len(split_sentences(res["simplified"])), 1)
        self.assertTrue(any("Long sentence" in f["reason"] for f in res["flags"]))

    def test_clean_boundary_is_split(self):
        out = simplify(CLEAN_SPLIT, 5)["simplified"]
        self.assertEqual(len(split_sentences(out)), 2)

    def test_flags_every_word_change_for_teacher(self):
        res = simplify(SAMPLE, 5)
        reasons = " ".join(f["reason"] for f in res["flags"])
        self.assertIn("Words replaced", reasons)
        self.assertIn("Check the meaning", reasons)


    def test_empty_and_short_text(self):
        self.assertEqual(simplify("", 5)["simplified"], "")
        self.assertEqual(simplify("Plants need light.", 5)["simplified"], "Plants need light.")
        self.assertEqual(readability(""), 0.0)


if __name__ == "__main__":
    unittest.main()
