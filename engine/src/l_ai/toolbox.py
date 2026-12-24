"""Sorts the tools of connectors, fits them to a model, and checks the values a model wants to use them with."""

import copy
import hashlib
import json
import math
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from jsonschema import Draft202012Validator, validators  # type: ignore[import-untyped]
from jsonschema.exceptions import SchemaError, UnknownType, best_match  # type: ignore[import-untyped]
from referencing import Registry
from referencing.exceptions import Unresolvable

from .context import tokens
from .models import Tool
from .models.base import strict_json
from .words import plain

_CHANGING = """
accept add append apply approve archive assign attach block book buy call cancel change clear click close comment commit
complete connect copy create decline delete deploy detach disable dismiss drop duplicate edit enable execute exec finish
follow forward grant import increment insert install invite issue join kick label launch leave like link make mark merge
modify move mute new open order patch pause pay play post publish purchase push put react reject remind remove rename
reopen reorder replace reply request reschedule reset resolve restart restore resume revoke run save schedule send set
share sign snooze star start stop submit subscribe sync tag toggle transfer trash trigger turn unarchive unassign undo
unfollow uninstall unlink unmute unpin pin unschedule unsubscribe untag update upload upsert vote watch write
"""
_LOOKING = """
browse check compare count crawl describe download explain export fetch filter find get inspect list look lookup ping
preview query read retrieve search show status summarize view whoami
"""
REMOVING = frozenset(["clear", "delete", "destroy", "drop", "erase", "purge", "remove", "trash", "uninstall", "wipe"])
CHANGING, LOOKING = frozenset(_CHANGING.split()), frozenset(_LOOKING.split())
FIND = Tool(
    "find_tools",
    "Looks for more tools among those of the person's connectors. Use it when none of the tools you have fits. The "
    "ones it finds can be used right after.",
    {
        "type": "object",
        "properties": {"what": {"type": "string", "description": "What the tool should do, in a few English words."}},
        "required": ["what"],
    },
)
BUILT_IN = "l-ai-"  # how the ids of the tools begin that L-Ai brings along
MAIL = re.compile(r"mail|outlook|inbox|imap|posteo|fastmail|بريد", re.I)


@dataclass(frozen=True)
class Usable:
    """A tool the person agreed to, with the connector it belongs to."""

    connector: str
    connector_name: str
    name: str
    title: str
    description: str
    inputs: dict[str, Any]
    print: str
    changes: bool
    private: bool  # nothing of it may reach a model in the cloud
    only_asked: bool


def parts_of(name: str) -> list[str]:
    """`getOpenTasks` and `get_open_tasks` are both: get, open, tasks."""
    return [part.lower() for part in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+", name)]


def seems_to_change(name: str, claims: dict[str, Any]) -> bool:
    """A first guess for the person to confirm. What isn't clear counts as a change."""
    verb = next((part for part in parts_of(name) if part in CHANGING or part in LOOKING), None)
    if claims.get("destructiveHint") is True and claims.get("readOnlyHint") is not True:
        return True
    if claims.get("readOnlyHint") is False or verb in CHANGING:
        return True
    return not (verb in LOOKING or claims.get("readOnlyHint") is True)


def removes(name: str) -> bool:
    """Whether something is gone afterwards, going by the first verb in the name."""
    return next((part for part in parts_of(name) if part in CHANGING or part in REMOVING), None) in REMOVING


def print_of(*about: Any) -> str:
    """Changes whenever anything about a tool changes."""
    text = json.dumps(about, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()[:24]


# --- what a model gets


@dataclass(frozen=True)
class Offer:
    tools: tuple[Tool, ...]
    by_name: dict[str, Usable]  # every one that can be used, also those that weren't offered
    more: bool  # whether some were left out


def name_for(connector: str, tool: str, taken: Iterable[str] = ()) -> str:
    """Letters that every model accepts, with the connector in front."""
    where = re.sub(r"[^a-z0-9]+", "_", plain(connector)).strip("_")[:24] or "connector"
    what = re.sub(r"[^A-Za-z0-9]+", "_", tool).strip("_")
    if not what.lower().startswith(where):
        what = f"{where}_{what}"
    name, number = what[:60], 1
    while name in taken:
        number += 1
        name = f"{what[:57]}_{number}"
    return name


LEVELS = ((1200, 300), (420, 140), (200, 70), (110, 0))  # letters for a tool and for each of its values


def offer(usable: list[Usable], room: int, said: str, used: Iterable[str] = ()) -> Offer:
    """As many tools as fit into [room] tokens, described as well as that allows.

    [used] names those that were used or found in this chat already. They always come along.
    """
    by_name: dict[str, Usable] = {}
    for one in usable:
        # What L-Ai brings along has names of its own, in every language.
        name = one.name if one.connector.startswith(BUILT_IN) else name_for(one.connector_name, one.name, by_name)
        by_name[name] = one
    if not by_name:
        return Offer((), {}, False)
    for level in LEVELS:
        tools = tuple(_as_tool(name, one, level) for name, one in by_name.items())
        if sum(map(size, tools)) <= room:
            return Offer(tools, by_name, False)
    kept = [name for name in used if name in by_name][-8:]
    chosen: list[Tool] = []
    left = room - size(FIND)
    for name in [*kept, *(name for name in find(by_name, said) if name not in kept)]:
        tool = _as_tool(name, by_name[name], LEVELS[1])
        if size(tool) > left:
            tool = _as_tool(name, by_name[name], LEVELS[3])
        # Only half of the room goes to guesses. The model can ask for others.
        if size(tool) <= left and (name in kept or left > room // 2 or not chosen):
            chosen.append(tool)
            left -= size(tool)
    order = list(by_name)
    chosen.sort(key=lambda tool: order.index(tool.name))  # the same ones in the same order can be read from memory
    return Offer((*chosen, FIND), by_name, True)


def size(tool: Tool) -> int:
    return tokens(tool.name) + tokens(tool.description) + tokens(json.dumps(tool.inputs, ensure_ascii=False)) + 20


def _as_tool(name: str, usable: Usable, level: tuple[int, int]) -> Tool:
    about = clipped(" ".join((usable.description or usable.title or usable.name).split()), level[0])
    return Tool(name, about, shortened(usable.inputs, level[1]))


def clipped(text: str, most: int) -> str:
    if len(text) <= most:
        return text
    cut = text[:most]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return cut[: end + 1] if end > most // 2 else cut.rsplit(" ", 1)[0] + "…"


def shortened(schema: Any, most: int, depth: int = 0) -> Any:
    """The same inputs with fewer words. What doesn't help to fill them in is left out."""
    if isinstance(schema, list):
        return [shortened(one, most, depth) for one in schema[:60]]
    if not isinstance(schema, dict):
        return schema
    found: dict[str, Any] = {}
    for key, value in schema.items():
        if key in ("$schema", "$id", "title", "examples", "$comment", "readOnly", "deprecated", "additionalProperties"):
            continue
        if key == "description":
            if most and isinstance(value, str):
                found[key] = clipped(" ".join(value.split()), most)
        elif key in ("properties", "$defs", "definitions") and isinstance(value, dict):
            found[key] = {name: shortened(one, most, depth + 1) for name, one in value.items()}
        elif key in ("enum", "const", "default", "required", "type", "format"):
            found[key] = value
        else:
            found[key] = shortened(value, most, depth + 1)
    if not depth:
        found.setdefault("type", "object")
        found.setdefault("properties", {})
    return found


MOST_STEPS = 20_000  # rules that are checked for one call

_SMALL = """
a an and are as at be by can do for from has have how i in is it me my of on or show that the this to was what when
which who will with you your please der die das ist und ein eine mir ich
"""
SMALL = frozenset(_SMALL.split())


def stems(text: str) -> list[str]:
    found = []
    for word in re.findall(r"[^\W_]+", plain(text)):
        if word not in SMALL and len(word) > 1:
            found.append(re.sub(r"(?<=\w{3})(ing|ed|es|s|en|e)$", "", word))
    return found


def find(by_name: dict[str, Usable], what: str, most: int = 8) -> list[str]:
    """The names of the tools that fit best to some words."""
    texts = {
        name: (set(stems(" ".join(parts_of(one.name)) + " " + one.title)), set(stems(one.description[:1500])))
        for name, one in by_name.items()
    }
    wanted = set(stems(what))
    scores: dict[str, float] = {}
    for word in wanted:
        holding = [name for name, (head, rest) in texts.items() if word in head or word in rest]
        for name in holding:
            rare = math.log(1 + len(texts) / len(holding))
            scores[name] = scores.get(name, 0) + rare * (3 if word in texts[name][0] else 1)
    return sorted(scores, key=lambda name: -scores[name])[:most]


# --- the values


def checked(values: dict[str, Any], schema: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    """The values as they will be sent, and what is wrong with them, in words for the model."""
    values = copy.deepcopy(values)
    properties = schema.get("properties")
    properties = properties if isinstance(properties, dict) else {}
    needed = schema.get("required")
    required = needed if isinstance(needed, list) else []
    if properties and len(values) == 1 and not (values.keys() & properties.keys()):
        only = next(iter(values.values()))
        if isinstance(only, dict) and only.keys() <= properties.keys():
            values = only  # wrapped once too often
    for name in list(values):
        about = properties.get(name)
        values[name] = _fitting(values[name], about)
        if name not in required and values[name] in (None, "") and not _takes_nothing(about):
            del values[name]  # small models write down everything they were offered
    order = list(properties)  # as the connector lists them: the title before the date
    values = dict(sorted(values.items(), key=lambda one: order.index(one[0]) if one[0] in order else len(order)))
    if len(json.dumps(values)) > 200_000:
        return values, "The values are too long."
    known = {name: one for name, one in schema.items() if name != "$schema"}
    try:
        error = _best_error(_calm(known), values)
    except (
        _TooMuch,
        SchemaError,
        UnknownType,
        Unresolvable,
        RecursionError,
        re.error,
        TypeError,
        ValueError,
        AttributeError,
    ):
        return values, None  # a strange description; the server will say what it thinks
    if error is None:
        if properties and schema.get("additionalProperties") is not True:
            unknown = [name for name in values if name not in properties]
            if unknown and not any(key in schema for key in ("patternProperties", "anyOf", "oneOf", "allOf", "$ref")):
                return values, f"There is no value called {unknown[0]!r}. There are: {', '.join(properties)}."
        return values, None
    place = ".".join(str(one) for one in error.absolute_path)
    return values, f"{place + ': ' if place else ''}{error.message[:300]}"


NO_RESULTS = re.compile(
    r"(?:there (?:are|were) )?(?:no|0|zero) (?:\w+ ){0,2}(?:results?|matches|hits|entries|pages)"
    r"(?: (?:were |was )?found)?"
    r"(?: for .{0,300})?[.!]?|"
    r"nothing (?:was )?found[.!]?|keine (?:ergebnisse|treffer)(?: gefunden)?[.!]?|لا توجد نتائج[.!]?",
    re.I,
)


def found_nothing(text: str) -> bool:
    """Whether a result is empty: no text, "No results.", or JSON in which every list is empty."""
    if not text.strip() or NO_RESULTS.fullmatch(text.strip()):
        return True
    try:
        said = json.loads(text)
    except (ValueError, RecursionError):
        return False
    lists = (
        [said]
        if isinstance(said, list)
        else [one for one in said.values() if isinstance(one, list)]
        if isinstance(said, dict)
        else []
    )
    return bool(lists) and not any(lists)


NAMED = ("properties", "$defs", "definitions", "dependentSchemas")  # here the keys are names, not rules
ENDLESS = (
    "pattern", "patternProperties", "uniqueItems", "unevaluatedItems", "unevaluatedProperties",
    "$id", "$anchor", "$dynamicAnchor", "$dynamicRef", "$recursiveRef", "$recursiveAnchor",
)  # fmt: skip
PATIENCE = 0.5  # seconds for checking one set of values


def _calm(schema: Any, names: bool = False) -> Any:
    """Without the rules that a hostile server could make endless to check."""
    if isinstance(schema, dict):
        return {
            key: value
            if key in ("enum", "const", "default") and not names
            else _calm(value, key in NAMED and not names)
            for key, value in schema.items()
            if names or (key not in ENDLESS and not (key == "additionalProperties" and "patternProperties" in schema))
        }
    return [_calm(one) for one in schema] if isinstance(schema, list) else schema


class _TooMuch(Exception):
    """A small description can ask for endless work."""


def _best_error(schema: dict[str, Any], values: dict[str, Any]) -> Any:
    steps, until = 0, time.monotonic() + PATIENCE

    def counted(rule: Any) -> Any:
        def check(*about: Any) -> Any:
            nonlocal steps
            steps += 1
            if steps > MOST_STEPS or time.monotonic() > until:
                raise _TooMuch
            return rule(*about)

        return check

    rules = {name: counted(rule) for name, rule in Draft202012Validator.VALIDATORS.items()}
    validator = validators.extend(Draft202012Validator, rules)
    return best_match(validator(schema, registry=Registry()).iter_errors(values))


def _types(about: Any) -> set[str]:
    if not isinstance(about, dict):
        return set()
    found = about.get("type")
    types = set(found) if isinstance(found, list) else {found} if isinstance(found, str) else set()
    for one in [*(about.get("anyOf") or []), *(about.get("oneOf") or [])]:
        types |= _types(one)
    return types


def _takes_nothing(about: Any) -> bool:
    return "null" in _types(about)


def _fitting(value: Any, about: Any) -> Any:
    """Puts right what small models often get wrong: "5" for 5, "true" for true, one thing for a list of one."""
    types = _types(about)
    if not types:
        return value
    if isinstance(value, str) and "string" not in types:
        text = value.strip()
        if "integer" in types and re.fullmatch(r"[+-]?\d{1,15}", text):
            return int(text)
        if "number" in types and re.fullmatch(r"[+-]?\d{1,15}(\.\d+)?", text):
            return float(text)
        if "boolean" in types and text.lower() in ("true", "false"):
            return text.lower() == "true"
        if types & {"array", "object"} and text[:1] in ("[", "{"):
            try:
                return _fitting(strict_json(text), about)
            except ValueError:
                return value
        if "null" in types and text.lower() in ("null", "none", ""):
            return None
    if isinstance(value, float) and value.is_integer() and "integer" in types and "number" not in types:
        return int(value)
    if isinstance(value, int | float) and not isinstance(value, bool) and types == {"string"}:
        return str(value)
    if types == {"array"} and not isinstance(value, list) and value not in (None, ""):
        return [value]
    if isinstance(value, dict) and isinstance(about.get("properties"), dict):
        return {name: _fitting(one, about["properties"].get(name)) for name, one in value.items()}
    if isinstance(value, list) and isinstance(about.get("items"), dict):
        return [_fitting(one, about["items"]) for one in value]
    return value
