import itertools
from random import Random

from school_analysis.comparison import Document, compare, jaccard, top_k
from school_analysis.features import extract


def doc(id, source, student=None, assignment="squares", method="token"):
    return Document(
        id,
        student or id,
        assignment,
        id,
        extract(source, ("from typing import Iterable",), method, 3),
    )


def test_format_and_template():
    a = doc("a", "x = 1\nfrom typing import Iterable\ny = 2")
    b = doc("b", "# comment\nx=1\nfrom typing import Iterable\ny=2")
    row = compare(a, b)
    assert row["score"] == 1
    assert row["template_lines"] == {"left": ((2, 2),), "right": ((3, 3),)}
    assert {(e["left_lines"], e["right_lines"]) for e in row["evidence"]} == {
        ((1, 1), (2, 2)),
        ((3, 3), (4, 4)),
    }


def test_empty_invalid():
    empty = doc("a", "")
    assert compare(empty, doc("b", "# hi"))["score"] is None
    assert compare(empty, doc("b", "x=0"))["score"] == 0
    assert "SyntaxError" in compare(empty, doc("bad", "def f(:"))["reason"]["bad"]


def test_template_uses_physical_python_lines():
    source = "x = 'a\u2028b'\nfrom typing import Iterable\ny = 2"
    pair = compare(doc("a", source), doc("b", source))
    assert pair["template_lines"]["left"] == ((2, 2),)
    assert {e["left_lines"] for e in pair["evidence"]} == {(1, 1), (3, 3)}


def test_ranking_and_versions():
    docs = [
        doc("a", "x=1"),
        doc("v", "x=1", "a"),
        doc("z", "x=1"),
        doc("b", "x=1"),
        doc("o", "x=1", assignment="other"),
    ]
    assert [r["right"] for r in top_k(docs[0], {d.id: d for d in docs}, 3)] == [
        "b",
        "z",
    ]


def test_jaccard_properties():
    rng = Random(2718)
    for _ in range(250):
        a, b = (set(rng.sample(list("abcdefgh"), rng.randrange(9))) for _ in range(2))
        for x, y in itertools.permutations((a, b)):
            result = jaccard(x, y)
            assert result == jaccard(y, x)
            if x or y:
                assert 0 <= result <= 1
            else:
                assert result is None
