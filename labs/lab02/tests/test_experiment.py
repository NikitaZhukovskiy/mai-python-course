import json
from itertools import combinations
from pathlib import Path

import pytest

from school_analysis.comparison import build_index, compare
from school_analysis.evaluation import choose_threshold, metrics, validate_labels
from school_analysis.features import Config, extract

ROOT = Path(__file__).resolve().parents[1]
CONFIG = Config.load(ROOT / "config.json")
DATA = ROOT / "data"


@pytest.mark.parametrize("method", ["token", "ast"])
def test_optimization_keeps_scores_and_evidence(method):
    before, errors = build_index(
        DATA / "submissions.jsonl", CONFIG, method, cache_size=0
    )
    after, other = build_index(DATA / "submissions.jsonl", CONFIG, method)
    assert not errors and not other
    for a, b in combinations(after, 2):
        assert compare(before[a], before[b]) == compare(after[a], after[b])


def test_ast_names_evidence_and_limits():
    a = "def foo(values):\n    result = sum(values)\n    return result"
    b = "# layout\ndef bar(items):\n    answer = sum(items)\n    return answer"
    left, right = [extract(s, (), "ast", 3) for s in (a, b)]
    assert left.reason is None and right.reason is None
    assert left.locations.keys() == right.locations.keys()
    for key, (first, last) in left.locations.items():
        assert right.locations[key] == (first + 1, last + 1)
        assert 1 <= first <= last <= 3
    assert any("sum" in key for key in left.locations)
    assert (
        extract(b.replace("sum", "max"), (), "ast", 3).locations.keys()
        != left.locations.keys()
    )
    for code in (
        "def broken(:",
        "def f(x):\n    return [i for i in x]",
        "def f(x):\n    return f(x)",
    ):
        features = extract(code, (), "ast", 3)
        assert features.reason and not features.locations


def test_disjoint_families_and_template_pairs():
    origins = json.loads((DATA / "origins.json").read_text(encoding="utf-8"))
    pairs = [
        json.loads(line)
        for line in (DATA / "pairs.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    index, errors = build_index(DATA / "submissions.jsonl", CONFIG, "token")
    assert not errors
    validate_labels(origins, pairs, set(index))
    assert (
        len(index) >= 30
        and len(pairs) >= 40
        and sum(p["template_only"] for p in pairs) >= 5
    )
    origins["families"]["test"].append(origins["families"]["validation"][0])
    with pytest.raises(ValueError):
        validate_labels(origins, pairs, set(index))


def test_metrics_and_threshold():
    result = metrics(
        [(True, 0.9), (True, None), (False, 0.8), (True, 0.1), (False, 0.4)], 0.5
    )
    assert [result[k] for k in ("tp", "fp", "fn", "tn")] == [1, 1, 1, 1]
    assert result["precision"] == result["recall"] == result["f1"] == 0.5
    assert result["abstention_rate"] == 0.2 and result["recall_all_positives"] == 1 / 3
    assert choose_threshold([(True, 0.8), (True, 0.8), (False, 0.6)]) == 0.8
    assert metrics([(True, None)], 0.8)["f1"] is None


def test_new_template():
    changed = Config("2", 3, {})
    a, _ = build_index(DATA / "submissions.jsonl", CONFIG, "token")
    b, _ = build_index(DATA / "submissions.jsonl", changed, "token")

    def pair(index):
        return compare(index["short-a-base"], index["short-b-base"])

    assert CONFIG.digest != changed.digest
    assert pair(a)["score"] == 0 < pair(b)["score"]
    assert pair(a)["template_lines"]["left"] == ((1, 1),)
    assert not pair(b)["template_lines"]["left"]


def test_lab1_partial_import_and_conflict(tmp_path):
    raw = json.loads(
        (DATA / "submissions.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    path = tmp_path / "mixed.jsonl"
    path.write_text(
        "\n".join(
            (
                "{bad",
                json.dumps(raw),
                json.dumps(raw | {"code": "print(0)"}),
                json.dumps(raw | {"submission_id": "another"}),
            )
        ),
        encoding="utf-8",
    )
    index, errors = build_index(path, CONFIG, "token")
    assert list(index) == [raw["submission_id"], "another"]
    assert [e["code"] for e in errors] == ["invalid_json", "conflict"]
    assert [e["line"] for e in errors] == [1, 3]


def test_window_exceeding_platform_limit(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"version": "1", "n": 10**100, "templates": {}}))
    with pytest.raises(ValueError, match="размер окна"):
        Config.load(path)
