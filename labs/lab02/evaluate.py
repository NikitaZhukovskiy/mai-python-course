"""Настроить пороги на validation и сохранить отчёты для фиксированных пар."""

import argparse
import json
import platform
import sys
from pathlib import Path

from school_lab.hashing import stable_hash

from school_analysis.cli import REPORT_VERSION
from school_analysis.comparison import build_index, compare
from school_analysis.evaluation import choose_threshold, metrics, validate_labels
from school_analysis.features import Config

ROOT = Path(__file__).parent


def evaluate(data: Path, config: Config, output: Path) -> dict:
    origins = json.loads((data / "origins.json").read_text(encoding="utf-8"))
    pairs = [
        json.loads(line)
        for line in (data / "pairs.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    result = {
        "report_version": REPORT_VERSION,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "split_strategy": "fixed_families",
        "seed": None,
        "families": origins["families"],
        "origins_hash": stable_hash(origins),
        "labels_hash": stable_hash(pairs),
        "config_hash": config.digest,
        "config_version": config.version,
        "methods": {},
    }
    output.mkdir(parents=True, exist_ok=True)
    evidence_rows = []
    for method in ("token", "ast"):
        index, errors = build_index(data / "submissions.jsonl", config, method)
        if errors:
            raise ValueError(f"Ошибки корпуса: {errors}")
        validate_labels(origins, pairs, set(index))
        result["corpus_hash"] = stable_hash({k: v.digest for k, v in index.items()})
        result["documents"] = len(index)
        method_result = {}
        for split in ("validation", "test"):
            sample = []
            details = []
            for pair in pairs:
                if pair["split"] == split:
                    row = compare(index[pair["left"]], index[pair["right"]])
                    sample.append((pair["derivation_relation"], row["score"]))
                    details.append(pair | row)
            if split == "validation":
                threshold = choose_threshold(sample)
                method_result["threshold"] = threshold
            method_result[split] = metrics(sample, threshold)
            for row in details:
                review = None if row["score"] is None else row["score"] >= threshold
                evidence_rows.append(
                    row
                    | {
                        "method": method,
                        "threshold": threshold,
                        "review_required": review,
                        "config_hash": config.digest,
                        "report_version": REPORT_VERSION,
                    }
                )
        result["methods"][method] = method_result
    with (output / "pair_reports.jsonl").open(
        "w", encoding="utf-8", newline="\n"
    ) as stream:
        for row in evidence_rows:
            stream.write(
                json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n"
            )
    (output / "quality.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "results")
    parser.add_argument("--config", type=Path, default=ROOT / "config.json")
    args = parser.parse_args()
    print(
        json.dumps(
            evaluate(ROOT / "data", Config.load(args.config), args.out)["methods"],
            indent=2,
        )
    )
