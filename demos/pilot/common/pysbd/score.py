"""How well pysbd finds the ends of sentences:   python3 cases/score.py [FILE...]      (default: all in cases/)

A file is a list of {"text", "sentences"}. An end counts as found when it is after the same character, whatever white space is there; the end of a
whole text does not count, since anybody finds that. Prints F1 for each file, and their mean."""

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))


def ends(sentences):
    at, out = 0, []
    for s in sentences:
        at += len("".join(s.split()))
        out.append(at)
    return set(out[:-1])


def f1(rows, segment):
    found = right = there = 0
    for r in rows:
        got, want = ends(segment(r["text"])), ends(r["sentences"])
        found, right, there = found + len(got), right + len(got & want), there + len(want)
    return 2 * right / (found + there) if found + there else 1.0


if __name__ == "__main__":
    import pysbd
    segment = pysbd.Segmenter(language="en", clean=False).segment
    files = [pathlib.Path(f) for f in sys.argv[1:]] or sorted(pathlib.Path(__file__).parent.glob("*.json"))
    scores = {f.name: f1(json.loads(f.read_text()), segment) for f in files}
    for name, v in scores.items():
        print(f"{name}\t{v:.4f}")
    print(f"mean\t{sum(scores.values()) / len(scores):.4f}")
