import ast
import io
import json
import sys
import tokenize
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from school_lab.hashing import stable_hash

type Span = tuple[int, int]
type Locations = dict[str, Span]


@dataclass(frozen=True)
class Config:
    version: str
    n: int
    templates: dict[str, list[str]]

    @classmethod
    def load(cls, path: Path) -> "Config":
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or set(data) != {"version", "n", "templates"}:
            raise ValueError("Ожидаются version, n и templates")
        if not isinstance(data["version"], str) or not data["version"].strip():
            raise ValueError("Укажите строковую версию конфигурации")
        if type(data["n"]) is not int or not 1 <= data["n"] <= sys.maxsize:
            raise ValueError(
                f"Допустимый размер окна n — целое число от 1 до {sys.maxsize}"
            )
        if not isinstance(data["templates"], dict) or not all(
            isinstance(items, list)
            and all(isinstance(s, str) and s.strip() for s in items)
            for items in data["templates"].values()
        ):
            raise ValueError(
                "templates задаёт список непустых блоков для каждого задания"
            )
        return cls(**data)

    @property
    def digest(self) -> str:
        return stable_hash(
            {"version": self.version, "n": self.n, "templates": self.templates}
        )


@dataclass(frozen=True)
class Features:
    locations: Mapping[str, Span]
    excluded: tuple[Span, ...]
    reason: str | None = None


SKIP = {
    tokenize.COMMENT,
    tokenize.NL,
    tokenize.NEWLINE,
    tokenize.INDENT,
    tokenize.DEDENT,
    tokenize.ENCODING,
    tokenize.ENDMARKER,
}


def token_features(code: str, excluded: set[int], n: int) -> Locations:
    window: deque[tokenize.TokenInfo] = deque(maxlen=n)
    found: Locations = {}
    for token in tokenize.generate_tokens(io.StringIO(code).readline):
        if token.type in SKIP:
            continue
        if token.type == tokenize.ERRORTOKEN:
            raise ValueError(f"Недопустимый токен в строке {token.start[0]}")
        window.append(token)
        if len(window) == n:
            start, end = window[0].start[0], window[-1].end[0]
            if any(i in excluded for i in range(start, end + 1)):
                continue
            key = json.dumps(
                [(t.type, t.string) for t in window],
                ensure_ascii=False,
                separators=(",", ":"),
            )
            found.setdefault(key, (start, end))
    return found


def physical_lines(code: str) -> list[str]:
    # Universal-newline reading matches Python's line numbering, including CRLF.
    return [line.removesuffix("\n") for line in io.StringIO(code, newline=None)]


def extract(code: str, templates: tuple[str, ...], method: str, n: int) -> Features:
    # Normalize physical newlines for tokenize and AST while retaining line numbers.
    code = code.replace("\r\n", "\n").replace("\r", "\n")
    lines = physical_lines(code)
    matches = set()
    for template in templates:
        block = physical_lines(template)
        width = len(block)
        if width:
            for start in range(len(lines) - width + 1):
                if lines[start : start + width] == block:
                    matches.add((start + 1, start + width))
    ranges = tuple(sorted(matches))
    excluded = {i for start, end in ranges for i in range(start, end + 1)}
    try:
        tree = ast.parse(code)
        if method == "token":
            locations = token_features(code, excluded, n)
        elif method == "ast":
            from .ast_method import ast_features

            locations = ast_features(tree, excluded)
        else:
            raise ValueError("Неизвестный метод")
        return Features(MappingProxyType(locations), ranges)
    except (SyntaxError, tokenize.TokenError, ValueError, RecursionError) as exc:
        return Features(MappingProxyType({}), ranges, f"{type(exc).__name__}: {exc}")
