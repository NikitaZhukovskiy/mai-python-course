import argparse
import asyncio
import json
import sqlite3
import sys
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

from school_lab.errors import SubmissionError
from school_lab.parsing import parse_submission
from school_lab.sources import JSONLSource

from .runner import Runner, SlowAdapter
from .sqlite_store import SQLiteStore, owner
from .store import JobError


def submit(store: SQLiteStore, path: Path) -> list[dict]:
    results: list[dict] = []
    with JSONLSource(path).open() as records:
        for record in records:
            try:
                if record.error:
                    raise record.error
                item = parse_submission(record.raw)
                results.append(
                    {"submission_id": item.submission_id, "status": store.submit(item)}
                )
            except SubmissionError as exc:
                results.append({"line": record.line_no, **exc.to_dict()})
            except JobError as exc:
                results.append({"line": record.line_no, "code": str(exc)})
    return results


async def batch(store: SQLiteStore, args: argparse.Namespace) -> list[dict]:
    if not args.key.strip():
        raise JobError("empty_key")
    adapter = SlowAdapter(args.delay, args.mode)
    rows = []
    async with Runner(store, args.limit, args.queue, args.timeout, adapter) as runner:
        store.recover()
        for i, sid in enumerate(args.ids):
            key = args.key if len(args.ids) == 1 else f"{args.key}/{i}"
            try:
                job = runner.enqueue(sid, key, args.analyzer, args.template)
                rows.append({"job_id": job.job_id})
            except JobError as exc:
                rows.append({"submission_id": sid, "code": str(exc)})
        while runner.tasks:
            for jid in store.cancellations():
                runner.cancel(jid)
            await asyncio.wait(
                list(runner.tasks.values()),
                timeout=0.05,
                return_when=asyncio.FIRST_COMPLETED,
            )
        await runner.wait()
    return [
        asdict(store.job(row["job_id"])) if "job_id" in row else row for row in rows
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="school-jobs")
    parser.add_argument("--db", type=Path, default=Path("jobs.sqlite3"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("submit").add_argument("path", type=Path)
    launch = commands.add_parser("analyze")
    launch.add_argument("ids", nargs="+")
    launch.add_argument("--key", required=True)
    launch.add_argument(
        "--analyzer",
        choices=["length", "template", "missing-explanation", "token", "ast"],
        default="length",
    )
    launch.add_argument("--template", default="from typing import Iterable")
    launch.add_argument("--limit", type=int, default=3)
    launch.add_argument("--queue", type=int, default=20)
    launch.add_argument("--timeout", type=float, default=10)
    launch.add_argument("--delay", type=float, default=0)
    launch.add_argument("--mode", choices=["ok", "error", "hang"], default="ok")
    commands.add_parser("status").add_argument("job_id", nargs="?")
    for name in ("cancel", "report"):
        commands.add_parser(name).add_argument("job_id")
    commands.add_parser("recover")
    args = parser.parse_args(argv)
    try:
        with closing(SQLiteStore(args.db)) as store:
            result: object
            match args.command:
                case "submit":
                    result = submit(store, args.path)
                case "analyze" | "recover":
                    with owner(args.db):
                        result = (
                            asyncio.run(batch(store, args))
                            if args.command == "analyze"
                            else {"recovered": store.recover()}
                        )
                case "status":
                    result = (
                        asdict(store.job(args.job_id))
                        if args.job_id
                        else [asdict(job) for job in store.history()]
                    )
                case "cancel":
                    result = {"cancel_requested": store.request_cancel(args.job_id)}
                case "report":
                    result = store.report(args.job_id)
                    if result is None:
                        raise JobError("report_unavailable")
        print(json.dumps(result, indent=2))
        if args.command in ("submit", "analyze") and isinstance(result, list):
            return int(
                any(
                    "code" in row
                    or row.get("status") in {"failed", "timed_out", "cancelled"}
                    for row in result
                )
            )
        return 0
    except (OSError, sqlite3.Error, ValueError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
