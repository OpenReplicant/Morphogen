"""What top_words must keep doing, on public examples (the held-out cases are elsewhere)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from topwords.core import top_words  # noqa: E402


class TopWords(unittest.TestCase):
    def test_most_frequent_first_ties_alphabetical(self):
        self.assertEqual(top_words("b a b c a b", 2), ["b", "a"])
        self.assertEqual(top_words("y x z", 2), ["x", "y"])

    def test_case_does_not_split_a_word(self):
        self.assertEqual(top_words("Apple apple APPLE fox", 1), ["apple"])

    def test_fewer_words_than_k(self):
        self.assertEqual(top_words("one", 3), ["one"])


if __name__ == "__main__":
    unittest.main()
