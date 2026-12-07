import argparse
import json
import sys
from pathlib import Path

from .acceptance import SubmissionService
from .importer import import_source
from .repositories import InMemorySubmissionRepository
from .sources import JSONLSource


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="school-lab")
    commands = parser.add_subparsers(dest="command", required=True)
    importer = commands.add_parser("import", help="Принять сдачи из JSONL")
    importer.add_argument("path", type=Path)
    args = parser.parse_args(argv)
    service = SubmissionService(InMemorySubmissionRepository())
    try:
        summary = import_source(JSONLSource(args.path), service)
    except OSError as exc:
        print(
            json.dumps({"code": "source_unavailable", "message": str(exc)}),
            file=sys.stderr,
        )
        return 2
    print(json.dumps(summary.to_dict(), ensure_ascii=False))
    return int(bool(summary.errors))


if __name__ == "__main__":
    raise SystemExit(main())
