from collections.abc import Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from copy import deepcopy
from dataclasses import dataclass
from io import StringIO
from pathlib import Path
from typing import Protocol

from .errors import SubmissionError
from .parsing import decode_json


@dataclass(frozen=True, slots=True)
class SourceRecord:
    line_no: int
    raw: object = None
    error: SubmissionError | None = None


class SubmissionSource(Protocol):
    def open(self) -> AbstractContextManager[Iterator[SourceRecord]]: ...


def parse_line(number: int, line: str) -> SourceRecord:
    try:
        return SourceRecord(number, decode_json(line))
    except SubmissionError as exc:
        return SourceRecord(number, error=exc)


class InMemorySource:
    def __init__(self, values: Sequence[object]) -> None:
        self._values = deepcopy(tuple(values))

    @contextmanager
    def open(self) -> Iterator[Iterator[SourceRecord]]:
        yield (SourceRecord(n, deepcopy(v)) for n, v in enumerate(self._values, 1))


class StringIOSource:
    """Читает с начала. Владелец потока сохраняет позицию и закрывает его сам."""

    def __init__(self, stream: StringIO) -> None:
        self.stream = stream

    @contextmanager
    def open(self) -> Iterator[Iterator[SourceRecord]]:
        position = self.stream.tell()
        self.stream.seek(0)
        try:
            yield (parse_line(n, line) for n, line in enumerate(self.stream, 1))
        finally:
            self.stream.seek(position)


class JSONLSource:
    """Лимит физической строки в байтах, включая перевод строки."""

    def __init__(self, path: Path, max_line_bytes: int = 1024 * 1024) -> None:
        if max_line_bytes <= 0:
            raise ValueError("Лимит строки должен быть положительным")
        self.path = path
        self.max_line_bytes = max_line_bytes

    @contextmanager
    def open(self) -> Iterator[Iterator[SourceRecord]]:
        with self.path.open("rb") as stream:

            def records() -> Iterator[SourceRecord]:
                limit = self.max_line_bytes
                number = 0
                while line := stream.readline(limit + 1):
                    number += 1
                    if len(line) > limit:
                        while line and not line.endswith(b"\n"):
                            line = stream.readline(limit + 1)
                        yield SourceRecord(
                            number,
                            error=SubmissionError(
                                "invalid_json", "json", "Превышен лимит байтов в строке"
                            ),
                        )
                        continue
                    try:
                        decoded = line.decode("utf-8")
                    except UnicodeDecodeError:
                        yield SourceRecord(
                            number,
                            error=SubmissionError(
                                "invalid_json", "json", "Ожидается UTF-8"
                            ),
                        )
                    else:
                        yield parse_line(number, decoded)

            yield records()
