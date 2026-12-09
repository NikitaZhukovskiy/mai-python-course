from collections.abc import Callable, Iterator
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from school_lab.errors import SubmissionError
from school_lab.hashing import submission_hash
from school_lab.parsing import parse_submission
from school_lab.sources import JSONLSource

from .features import Config, Features, extract


@dataclass(frozen=True)
class Document:
    id: str
    student: str
    assignment: str
    digest: str
    features: Features


def documents(
    path: Path,
    config: Config,
    method: str,
    extractor: Callable[[str, tuple[str, ...], str, int], Features] = extract,
) -> Iterator[Document | dict]:
    with JSONLSource(path).open() as records:
        for record in records:
            try:
                if record.error:
                    raise record.error
                item = parse_submission(record.raw)
            except SubmissionError as exc:
                yield {"line": record.line_no, **exc.to_dict()}
                continue
            blocks = tuple(config.templates.get(item.assignment_id, ()))
            yield Document(
                item.submission_id,
                item.student_id,
                item.assignment_id,
                submission_hash(item),
                extractor(item.code, blocks, method, config.n),
            )


def build_index(
    path: Path, config: Config, method: str, *, cache_size: int = 128
) -> tuple[dict[str, Document], list[dict]]:
    index: dict[str, Document] = {}
    errors = []
    extractor = lru_cache(maxsize=cache_size)(extract) if cache_size else extract
    for line, row in enumerate(documents(path, config, method, extractor), 1):
        if isinstance(row, dict):
            errors.append(row)
        elif row.id in index and row.digest != index[row.id].digest:
            errors.append({"line": line, "code": "conflict", "submission_id": row.id})
        else:
            index[row.id] = row
    return index, errors


def eligible(a: Document, b: Document) -> bool:
    return a.id != b.id and a.student != b.student and a.assignment == b.assignment


def jaccard(a: AbstractSet[str], b: AbstractSet[str]) -> float | None:
    common = len(a & b)
    union = len(a) + len(b) - common
    return common / union if union else None


def compare(a: Document, b: Document) -> dict:
    if not eligible(a, b):
        raise ValueError("Нужны разные студенты одного задания")
    left, right = a.features, b.features
    reasons = {doc.id: doc.features.reason for doc in (a, b) if doc.features.reason}
    x, y = left.locations, right.locations
    score = None if reasons else jaccard(x.keys(), y.keys())
    evidence = (
        [
            {"feature": key, "left_lines": x[key], "right_lines": y[key]}
            for key in sorted(x.keys() & y.keys())[:3]
        ]
        if score is not None
        else []
    )
    return {
        "left": a.id,
        "right": b.id,
        "left_hash": a.digest,
        "right_hash": b.digest,
        "score": score,
        "reason": reasons or ("empty_union" if score is None else None),
        "template_lines": {"left": left.excluded, "right": right.excluded},
        "evidence": evidence,
    }


def top_k(query: Document, index: dict[str, Document], k: int) -> list[dict]:
    if k < 1:
        raise ValueError("k должно быть положительным")
    rows = (compare(query, row) for row in index.values() if eligible(query, row))
    return sorted(
        (r for r in rows if r["score"] is not None),
        key=lambda r: (-r["score"], r["right"]),
    )[:k]
