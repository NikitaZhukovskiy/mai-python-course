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
        sub.add_argument("--config", type=Path, default=Path("config.json"))
        sub.add_argument("--corpus", type=Path, default=Path("data/submissions.jsonl"))
    args = parser.parse_args(argv)
    try:
        config = Config.load(args.config)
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
        print(
            json.dumps(
                {
                    "report_version": REPORT_VERSION,
                    "config_version": config.version,
                    "config_hash": config.digest,
                    "method": args.method,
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
