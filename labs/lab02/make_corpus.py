"""Построить синтетические сдачи, происхождение и фиксированные пары."""

import itertools
import json
import re
from pathlib import Path

from school_lab.hashing import canonical_json

DATA = Path(__file__).parent / "data"
HEADER = "from typing import Iterable\n"
# Корневые сценарии заданы до вычисления признаков. Варианты наследуются только внутри семейства.
ROOTS = {
    "accumulate": """def solve(values):
    total = 0
    for value in values:
        if value >= 0:
            total += value * value
    return total""",
    "while": """def solve(values):
    pos = 0
    total = 0
    while pos < len(values):
        value = values[pos]
        pos += 1
        if value >= 0:
            total += pow(value, 2)
    return total""",
    "list": """def solve(values):
    terms = [value ** 2 for value in values if value >= 0]
    return sum(terms)""",
    "absolute": """def solve(values):
    total = 0
    for value in values:
        total += max(0, value) ** 2
    return total""",
    "early": """def solve(values):
    if not values:
        return 0
    head, *tail = values
    return max(0, head) ** 2 + solve(tail)""",
    "guard": """def solve(values):
    total = 0
    for value in values:
        if value < 0:
            continue
        total += value ** 2
    return total""",
    "short-a": "left = 1",
    "short-b": "right = 2",
    "single-a": """def solve(values):
    return sum(values)""",
    "single-b": """def solve(numbers):
    return sum(numbers)""",
    "generator": """def solve(values):
    return sum(value ** 2 for value in values if value >= 0)""",
}
SPLIT = {
    "validation": ["accumulate", "while", "list", "absolute", "early"],
    "test": ["guard", "short-a", "short-b", "single-a", "single-b", "generator"],
}
RENAMES = {
    name: f"local_{i}"
    for i, name in enumerate(
        (
            "values",
            "value",
            "total",
            "pos",
            "terms",
            "head",
            "tail",
            "left",
            "right",
            "numbers",
        )
    )
}


def main() -> None:
    DATA.mkdir(exist_ok=True)
    docs, metadata, pairs = [], {}, []
    for family, root in ROOTS.items():
        renamed = re.sub(r"\b[A-Za-z_]\w*\b", lambda m: RENAMES.get(m[0], m[0]), root)
        for variant, body in (
            ("base", root),
            ("copy", root),
            ("layout", "# пояснение\n\n" + root.replace(" = ", "=")),
            ("rename", renamed),
        ):
            id = f"{family}-{variant}"
            docs.append(
                {
                    "schema_version": 1,
                    "submission_id": id,
                    "assignment_id": "squares",
                    "student_id": f"student-{id}",
                    "submitted_at": "2026-09-01T10:00:00+00:00",
                    "text": "Синтетический пример для анализа сходства.",
                    "code": HEADER + "\n" + body + "\n",
                    "template_id": "typing-import",
                    "ai_declaration": {
                        "used": True,
                        "tool": "OpenAI Codex",
                        "purpose": "Синтетический корпус",
                        "verified_by_student": False,
                    },
                }
            )
            metadata[id] = {
                "family_id": family,
                "assignment_id": "squares",
                "variant": variant,
                "parent_id": None if variant == "base" else family + "-base",
            }
    for split, families in SPLIT.items():
        ids = sorted(id for id, row in metadata.items() if row["family_id"] in families)
        for left, right in itertools.combinations(ids, 2):
            a, b = (metadata[k]["family_id"] for k in (left, right))
            pairs.append(
                {
                    "left": left,
                    "right": right,
                    "split": split,
                    "derivation_relation": a == b,
                    "template_only": {a, b} == {"short-a", "short-b"},
                }
            )
    for file, rows in (("submissions.jsonl", docs), ("pairs.jsonl", pairs)):
        (DATA / file).write_bytes(
            ("".join(canonical_json(row) + "\n" for row in rows)).encode()
        )
    (DATA / "origins.json").write_bytes(
        (
            json.dumps(
                {"families": SPLIT, "documents": metadata}, indent=2, ensure_ascii=False
            )
            + "\n"
        ).encode()
    )


if __name__ == "__main__":
    main()
