"""Show a long list in parts. A list that fits in one part looks as if there were no parts at all."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING
from urllib.parse import parse_qsl, urlencode, urlsplit

if TYPE_CHECKING:  # The data layer uses this module too and runs without the web packages.
    from fastapi import Request

SIZE = 100
MAX_SEARCH = 80


@dataclass(frozen=True)
class Part:
    number: int
    last: int
    size: int
    links: dict[str, str]  # "previous" and "next", where there is one

    @property
    def offset(self) -> int:
        return (self.number - 1) * self.size


def search_words(request: Request) -> str:
    return request.query_params.get("q", "").strip()[:MAX_SEARCH]


def like(words: str) -> str:
    """The search words as a LIKE pattern for ESCAPE '\\'. % and _ are ordinary characters to the owner."""
    return "%" + words.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def part(request: Request, total: int, path: str, *, size: int = SIZE, name: str = "page", place: str = "") -> Part:
    """The part that the address asks for. A number past the end, as after a removal, shows the last part."""
    typed = request.query_params.get(name, "")
    last = max(1, -(-total // size))
    number = min(last, max(1, int(typed))) if typed.isascii() and typed.isdigit() and len(typed) < 10 else 1
    others = [(key, value) for key, value in request.query_params.multi_items() if key not in (name, "notice")]

    def link(target: int) -> str:
        return path + "?" + urlencode([*others, (name, target)]) + place

    links = {word: link(target) for word, target in (("previous", number - 1), ("next", number + 1)) if 1 <= target <= last}
    return Part(number, last, size, links)


def back(request: Request, path: str, **changes: str) -> str:
    """Where a form on this page returns to: the same part, group and search it was sent from."""
    came = urlsplit(request.headers.get("referer", ""))
    kept = [pair for pair in parse_qsl(came.query, max_num_fields=20) if pair[0] not in ("notice", *changes)] if came.path == path else []
    query = urlencode([*kept, *changes.items()])
    return path + ("?" + query if query else "")
