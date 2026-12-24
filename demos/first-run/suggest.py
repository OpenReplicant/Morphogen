"""Suggest the word that was meant: python3 suggest.py FILE, where FILE holds one misspelled word."""

import pathlib
import sys


def distance(a, b):
    """How many letters have to be added, taken away or replaced to make b out of a."""
    if not a or not b:
        return len(a) + len(b)
    return min(distance(a[1:], b) + 1, distance(a, b[1:]) + 1, distance(a[1:], b[1:]) + (a[0] != b[0]))


words = pathlib.Path(__file__).with_name("words.txt").read_text().split()
typed = pathlib.Path(sys.argv[1]).read_text().strip()
print(min(words, key=lambda w: (distance(typed, w), w)))
