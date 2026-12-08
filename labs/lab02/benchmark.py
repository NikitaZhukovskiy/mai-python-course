"""Повторяемые замеры синхронного потока JSONL → индекс признаков."""

import argparse
import cProfile
import gc
import io
import json
import platform
import pstats
import random
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path
from statistics import median

from school_analysis.comparison import build_index
from school_analysis.features import Config

SEED = 2718
ROOT = Path(__file__).parent


def make_load(path: Path, size: int) -> None:
    with (ROOT / "data/submissions.jsonl").open(encoding="utf-8") as source:
        sample = json.loads(next(source))
    rng = random.Random(SEED)
    with path.open("w", encoding="utf-8") as stream:
        for i in range(size):
            value = dict(
                sample,
                submission_id=f"load-{i}",
                student_id=f"author-{i}",
                code=f"def solve(x):\n    return x + {rng.randrange(17)}\n",
            )
            stream.write(json.dumps(value) + "\n")


def measure(config: Config, cached: bool) -> dict:
    report = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "seed": SEED,
        "config_hash": config.digest,
        "method": "token",
        "cache": cached,
        "runs": [],
    }

    def build(path: Path, size: int) -> None:
        index, errors = build_index(
            path, config, "token", cache_size=128 if cached else 0
        )
        assert len(index) == size and not errors

    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "load.jsonl"
        for size in (100, 1000, 5000):
            make_load(path, size)
            wall, peaks = [], []
            for _ in range(3):
                gc.collect()
                start = time.perf_counter()
                build(path, size)
                wall.append(time.perf_counter() - start)
                gc.collect()
                tracemalloc.start()
                try:
                    build(path, size)
                    peaks.append(tracemalloc.get_traced_memory()[1])
                finally:
                    tracemalloc.stop()
            report["runs"].append(
                {
                    "records": size,
                    "wall_seconds": wall,
                    "python_peak_bytes": peaks,
                    "median_seconds": median(wall),
                    "median_peak_bytes": median(peaks),
                }
            )
        make_load(path, 1000)
        profile = cProfile.Profile()
        profile.runcall(build, path, 1000)
        buffer = io.StringIO()
        pstats.Stats(profile, stream=buffer).strip_dirs().sort_stats(
            "cumtime"
        ).print_stats(16)
        report["profile_1000"] = buffer.getvalue()
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cached", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = measure(Config.load(ROOT / "config.json"), args.cached)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(args.out)
    for row in result["runs"]:
        print(
            row["records"],
            round(row["median_seconds"], 4),
            "s",
            round(row["median_peak_bytes"] / 1024**2, 3),
            "MiB",
        )


if __name__ == "__main__":
    main()
