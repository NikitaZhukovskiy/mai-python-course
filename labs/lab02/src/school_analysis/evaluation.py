from collections import Counter
from collections.abc import Sequence

type LabeledScore = tuple[bool, float | None]


def ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def metrics(rows: Sequence[LabeledScore], threshold: float) -> dict:
    counts: Counter[str] = Counter()
    for label, score in rows:
        if score is None:
            counts["abstained_positive" if label else "abstained_negative"] += 1
        elif score >= threshold:
            counts["tp" if label else "fp"] += 1
        else:
            counts["fn" if label else "tn"] += 1
    tp, fp, fn = counts["tp"], counts["fp"], counts["fn"]
    abstained = counts["abstained_positive"] + counts["abstained_negative"]
    return {
        name: counts[name]
        for name in ("tp", "fp", "fn", "tn", "abstained_positive", "abstained_negative")
    } | {
        "pairs": len(rows),
        "precision": ratio(tp, tp + fp),
        "recall": ratio(tp, tp + fn),
        "f1": ratio(2 * tp, 2 * tp + fp + fn),
        "abstention_rate": ratio(abstained, len(rows)),
        "recall_all_positives": ratio(tp, tp + fn + counts["abstained_positive"]),
    }


def choose_threshold(validation: Sequence[LabeledScore]) -> float:
    candidates = {score for _, score in validation if score is not None}
    if not candidates or not any(
        label and score is not None for label, score in validation
    ):
        raise ValueError(
            "Для настройки нужен хотя бы один положительный пример с оценкой"
        )

    def objective(t: float) -> tuple[float, float]:
        return metrics(validation, t)["f1"] or 0.0, t

    return max(candidates, key=objective)


def validate_labels(origins: dict, pairs: list[dict], ids: set[str]) -> None:
    groups = origins["families"]
    if set(groups) != {"validation", "test"} or set(groups["validation"]) & set(
        groups["test"]
    ):
        raise ValueError("Семейства настройки и оценки должны быть раздельными")
    documents = origins["documents"]
    if ids != set(documents):
        raise ValueError("Сдачи корпуса и манифеста различаются")
    for row in documents.values():
        parent = row["parent_id"]
        if parent is not None and (
            parent not in documents
            or documents[parent]["family_id"] != row["family_id"]
        ):
            raise ValueError("Производная работа вышла за пределы семейства")
    seen = set()
    for pair in pairs:
        left, right = pair["left"], pair["right"]
        key = tuple(sorted((left, right)))
        if left == right or key in seen:
            raise ValueError("Повторная пара или self-match")
        seen.add(key)
        a, b = documents[left]["family_id"], documents[right]["family_id"]
        if a not in groups[pair["split"]] or b not in groups[pair["split"]]:
            raise ValueError("Пара пересекает границу разбиения")
        if type(pair["derivation_relation"]) is not bool or pair[
            "derivation_relation"
        ] != (a == b):
            raise ValueError("Метка расходится с происхождением")
        if type(pair["template_only"]) is not bool or (
            pair["template_only"] and a == b
        ):
            raise ValueError("Неверная метка общего шаблона")
