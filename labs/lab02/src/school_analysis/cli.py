import argparse
import json
import sys
from pathlib import Path

from .comparison import build_index, compare, top_k
from .features import Config

REPORT_VERSION = "2.0"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Сравнить учебные сдачи")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("compare", "top"):
        sub = commands.add_parser(name)
        sub.add_argument("left")
        if name == "compare":
            sub.add_argument("right")
        else:
            sub.add_argument("-k", type=int, default=3)
        sub.add_argument("--method", choices=("token", "ast"), default="token")
        sub.add_argument(
            "--threshold", type=float, help="Порог для ручной проверки (0–1)"
        )
        sub.add_argument("--config", type=Path, default=Path("config.json"))
        sub.add_argument("--corpus", type=Path, default=Path("data/submissions.jsonl"))
    args = parser.parse_args(argv)
    try:
        config = Config.load(args.config)
        if args.threshold is not None and not 0 <= args.threshold <= 1:
            raise ValueError("Порог должен быть числом от 0 до 1")
        index, errors = build_index(args.corpus, config, args.method)
        if args.left not in index or (
            args.command == "compare" and args.right not in index
        ):
            raise ValueError("ID сдачи отсутствует в корпусе")
        left = index[args.left]
        result = (
            compare(left, index[args.right])
            if args.command == "compare"
            else top_k(left, index, args.k)
        )
        for row in result if isinstance(result, list) else [result]:
            row["review_required"] = (
                row["score"] >= args.threshold
                if row["score"] is not None and args.threshold is not None
                else None
            )
        print(
            json.dumps(
                {
                    "report_version": REPORT_VERSION,
                    "config_version": config.version,
                    "config_hash": config.digest,
                    "method": args.method,
                    "threshold": args.threshold,
                    "query_error": left.features.reason,
                    "result": result,
                    "input_errors": errors,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return int(bool(errors))
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
