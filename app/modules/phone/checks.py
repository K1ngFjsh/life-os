"""Check what a phone sends against catalog.json, whatever the phone has checked already."""
from __future__ import annotations

import json
import math
import re
from datetime import date
from pathlib import Path

from app.modules.cards.logic import has_long_digit_run
from app.modules.fitness import logic as fitness
from app.text import clean_text

CATALOG = json.loads((Path(__file__).parent / "catalog.json").read_text(encoding="utf-8"))
MODULES = {module["id"]: module for module in CATALOG["modules"]}
ACTIONS = {(module["id"], action["id"]): action for module in CATALOG["modules"] for action in module["actions"]}
SOURCES = {"camera", "voice", "typed", "ai", "device"}
MAX_ID = 2**53 - 1
MAX_TEXT = 10_000
# These always hold something, so clearing them would store a default the owner never chose.
ALWAYS_SET = {"status", "purpose", "remind_days", "for_rain", "every_trip", "priority", "pct", "active"}
_BAD = object()


class Refused(ValueError):
    """The request cannot be carried out. The owner sees the text, in the language of the app."""

    def __init__(self, message: str, english: str, code: str = "refused", status: int = 400):
        super().__init__(message)
        self.english, self.code, self.status = english, code, status


def _number(value) -> bool:
    # Sizes first: math.isfinite fails on a whole number too long for a float, and SQLite on one above 64 bits.
    return isinstance(value, (int, float)) and not isinstance(value, bool) and -MAX_ID <= value <= MAX_ID


def _day(value) -> date | None:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return None
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return None
    return day if day.year <= 2200 else None  # Later years break sums with dates.


def _value(field: dict, value, today: date):
    """Return the value in the form that is stored, None when it is empty, or _BAD."""
    kind = field["type"]
    if value is None or isinstance(value, str) and not value.strip():
        return None
    if kind in {"text", "longtext"}:
        if _number(value):
            value = str(value)
        if not isinstance(value, str):
            return _BAD
        text = clean_text(value, kind == "longtext")
        if "digits" in field:
            return text if re.fullmatch(f"[0-9]{{{field['digits']}}}", text) else _BAD
        if "letters" in field:
            return text.upper() if re.fullmatch(f"[A-Za-z]{{{field['letters']}}}", text) else _BAD
        if field.get("url") and not re.fullmatch(r"https?://[^\s/]+\S*", text, re.IGNORECASE):
            return _BAD
        if len(text) > field.get("max", 120) or not text:
            return _BAD
        return fitness.tidy(field["format"], text) or _BAD if "format" in field else text
    if kind in {"integer", "number"}:
        if isinstance(value, str):
            plain = re.sub(r"[\s,]", "", value)
            if not re.fullmatch(r"[+-]?[0-9]{1,15}(\.[0-9]{1,15})?", plain):
                return _BAD
            value = float(plain) if "." in plain else int(plain)
        if not _number(value) or kind == "integer" and value != int(value):
            return _BAD
        if value < field.get("min", -math.inf) or value > field.get("max", math.inf):
            return _BAD
        if "step" in field and (value / field["step"]) % 1:
            return _BAD
        return int(value) if kind == "integer" else value
    if kind == "date":
        day = _day(value)
        return value if day and not (field.get("past") and day > today) else _BAD
    if kind == "time":
        return value if isinstance(value, str) and re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", value) else _BAD
    if kind == "enum":
        text = value if isinstance(value, str) else str(value) if _number(value) else None
        return text if text in {option["value"] for option in field["options"]} else _BAD
    if kind == "boolean":
        return value if isinstance(value, bool) else _BAD
    if kind in {"weekdays", "months"}:
        first, last = (0, 6) if kind == "weekdays" else (1, 12)
        if not isinstance(value, list) or not all(type(number) is int and first <= number <= last for number in value):
            return _BAD
        return sorted(set(value)) or None
    if kind == "ref":
        if field["ref"] == "signals.day":
            return value if _day(value) else _BAD
        if field["ref"] == "news.item":
            return value if isinstance(value, str) and len(value) <= 300 else _BAD
        if isinstance(value, str) and re.fullmatch(r"[0-9]{1,16}", value):
            value = int(value)
        return value if type(value) is int and 0 < value <= MAX_ID else _BAD
    raise RuntimeError(f"Unknown field type in catalog.json: {kind}")


def find(module, action) -> dict:
    spec = ACTIONS.get((module, action)) if isinstance(module, str) and isinstance(action, str) else None
    if spec is None:
        raise Refused("LIFE-OS 不认识这种操作。请更新应用或 LIFE-OS。",
                      "LIFE-OS does not know this kind of change. Update the app or LIFE-OS.")
    return spec


def _known(spec: dict, args) -> dict:
    if not isinstance(args, dict) or not args.keys() <= {field["key"] for field in spec["fields"]}:
        raise Refused("内容里有 LIFE-OS 不认识的字段。", "This has a field that LIFE-OS does not know. Update the app or LIFE-OS.")
    return args


def _no_card_number(module: str, *texts) -> None:
    if module == "cards" and any(has_long_digit_run(text) for text in texts if isinstance(text, str)):
        raise Refused("内容里有一长串数字，像是完整卡号，所以没有保存。这里只记尾号 4 位。",
                      "This holds a long number that looks like a full card number, so it was not saved. Enter only the last 4 digits.")


def check_args(module: str, action: str, args, today: date) -> dict:
    """Return clean args, or refuse with the names of the fields to correct."""
    spec = find(module, action)
    _no_card_number(module, *_known(spec, args).values())
    clean, bad = {}, set()
    editing = spec["kind"] == "edit"
    # What a new record must have, an edit must not clear.
    needed = {field["key"] for field in ACTIONS.get((module, action.replace("edit_", "add_")), spec)["fields"]
              if field.get("required") or field["key"] in ALWAYS_SET} if editing else set()
    for field in spec["fields"]:
        key = field["key"]
        if key not in args:
            if field.get("required"):
                bad.add(key)
            continue
        value = _value(field, args[key], today)
        if value is _BAD or value is None and (field.get("required") or key in needed):
            bad.add(key)
        elif value is not None or editing or action == "record_day":  # Null clears; a key left out changes nothing.
            clean[key] = value

    if action == "add_visit":
        if clean.get("restaurant_id"):
            clean.pop("restaurant_name", None)
        elif not clean.get("restaurant_name"):
            bad.add("restaurant_id")
    if action == "add_reminder" and clean.get("repeat") == "weekly" and not clean.get("weekdays"):
        bad.add("weekdays")
    if action == "add_reminder" and clean.get("repeat") == "interval" and not clean.get("every_days"):
        bad.add("every_days")
    for first, last in (("start_date", "end_date"), ("date", "end_date"), ("arrive", "depart")):
        if clean.get(first) and clean.get(last) and clean[last] < clean[first]:
            bad.add(last)
    if clean.get("delta") == 0:
        bad.add("delta")
    if bad:
        labels = [field["label"] for field in spec["fields"] if field["key"] in bad]
        raise Refused(f"请填写或更正：{'、'.join(label['zh'] for label in labels)}。",
                      f"Fill in or correct: {'; '.join(label['en'] for label in labels)}.")
    if editing and clean.keys() <= {"id"}:
        raise Refused("没有要修改的内容。", "There is nothing to change. Correct a field first.")
    return clean


def check_proposal(item) -> dict:
    """A suggestion may be incomplete or out of range, because the owner corrects it before it is stored."""
    if not isinstance(item, dict) or item.keys() != {"client_id", "module", "action", "args", "unsure", "source", "note", "group"}:
        raise Refused("建议的格式不对。请更新应用或 LIFE-OS。",
                      "LIFE-OS cannot read this suggestion. Update the app or LIFE-OS.")
    spec = find(item["module"], item["action"])
    args, note = _known(spec, item["args"]), item["note"]
    for value in args.values():
        if not (value is None or isinstance(value, bool) or _number(value)
                or isinstance(value, str) and len(value) <= MAX_TEXT
                or isinstance(value, list) and len(value) <= 12 and all(type(day) is int and _number(day) for day in value)):
            raise Refused("建议里有内容太长或格式不对。", "Something in this suggestion is too long or not valid. Shorten or correct it.")
    _no_card_number(item["module"], note, *args.values())
    if (not isinstance(item["client_id"], str) or not 1 <= len(item["client_id"]) <= 200
            or not isinstance(item["source"], str) or item["source"] not in SOURCES
            or not (note is None or isinstance(note, str) and len(note) <= MAX_TEXT)
            or not (item["group"] is None or isinstance(item["group"], str) and len(item["group"]) <= 200)
            or not isinstance(item["unsure"], list) or not all(isinstance(key, str) for key in item["unsure"])
            or not set(item["unsure"]) <= {field["key"] for field in spec["fields"]}):
        raise Refused("建议的编号、来源或说明无效。",
                      "The number, source or note of this suggestion is not valid. Update the app or LIFE-OS.")
    return item
