"""Works out sums and days. Small models are often wrong about both, and code never is."""

import ast
import math
import operator
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta
from decimal import Decimal, localcontext
from fractions import Fraction
from typing import Any

from .. import dates
from . import NotThere

Number = Fraction | float
MOST_LETTERS = 2000
MOST_DIGITS = 4000  # of a whole number, before it gets too long to be worth anything
SIGNS = str.maketrans({"×": "*", "·": "*", "÷": "/", "−": "-", "–": "-", "٪": "%", "٫": ".", "٬": ",", "،": ",",
                       **{chr(0x660 + digit): str(digit) for digit in range(10)}})  # fmt: skip
WRONG = "This can't be worked out. Write only a sum, such as (12.5 + 3) * 4, 15% of 80, sqrt(2), 2^10 or mean(3, 4, 8)."
NAMES: dict[str, float] = {"pi": math.pi, "e": math.e, "tau": math.tau}


def _mean(*values: Number) -> Number:
    return sum(values, Fraction(0)) / len(values)


def _median(*values: Number) -> Number:
    ordered, middle = sorted(values), len(values) // 2
    return ordered[middle] if len(values) % 2 else (ordered[middle - 1] + ordered[middle]) / 2


def _root(value: Number) -> Number:
    if isinstance(value, Fraction) and value >= 0:
        top, bottom = math.isqrt(value.numerator), math.isqrt(value.denominator)
        if top * top == value.numerator and bottom * bottom == value.denominator:
            return Fraction(top, bottom)
    return math.sqrt(value)


def _round(value: Number, places: Number = Fraction(0)) -> Number:
    """Half goes up, as people learn it."""
    step = Fraction(10) ** int(places)
    exact = Fraction(value) * step
    return Fraction(math.floor(abs(exact) + Fraction(1, 2))) / step * (1 if exact >= 0 else -1)


def _whole(function: Callable[[int], int]) -> Callable[[Number], Number]:
    def work(value: Number) -> Number:
        if value != int(value) or not 0 <= value <= 1000:
            raise NotThere("Only whole numbers from 0 to 1000 fit here.")
        return Fraction(function(int(value)))

    return work


FUNCTIONS: dict[str, Callable[..., Number]] = {
    "sqrt": _root, "round": _round, "abs": abs, "min": min, "max": max, "mean": _mean, "average": _mean, "avg": _mean,
    "median": _median, "sum": lambda *values: sum(values, Fraction(0)), "floor": lambda one: Fraction(math.floor(one)),
    "ceil": lambda one: Fraction(math.ceil(one)), "exp": math.exp, "ln": math.log, "log": math.log,
    "log10": math.log10, "log2": math.log2, "sin": math.sin, "cos": math.cos, "tan": math.tan, "asin": math.asin,
    "acos": math.acos, "atan": math.atan, "radians": math.radians, "degrees": math.degrees,
    "factorial": _whole(math.factorial),
}  # fmt: skip
SIMPLE: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.Mod: operator.mod,
}  # fmt: skip


def work_out(text: str) -> str:
    """Each sum of [text] with its result, one for each line."""
    if len(text) > MOST_LETTERS:
        raise NotThere("That is too long. Work it out in parts.")
    lines = [one.strip().rstrip("=").strip() for one in re.split(r"[\n;]", text) if one.strip()]
    if not lines:
        raise NotThere(WRONG)
    return "\n".join(f"{line} = {_shown(_value(line))}" for line in lines)


def _tidied(text: str) -> str:
    text = text.translate(SIGNS)
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)  # 1,234,567
    text = re.sub(r"(?<=\d)[ \u00a0\u202f'](?=\d{3}(?!\d))", "", text)
    text = re.sub(r"[$€£¥]", "", text)
    text = re.sub(r"(\d(?:[\d.]*))\s*%\s*(?:of|von|من)\s", r"(\1/100)*", text, flags=re.I)
    # "80 + 15%" is meant as in a shop: 15% of the 80.
    text = re.sub(r"^([^%]+?)\s*([+-])\s*(\d[\d.]*)\s*%$", r"(\1)*(1\2\3/100)", text)
    text = re.sub(r"(\d(?:[\d.]*))\s*%(?!\s*[\d(a-z])", r"(\1/100)", text)
    text = re.sub(r"(?<=[\d)])\s*[xX]\s*(?=[\d(])", "*", text)
    return text.replace("^", "**").replace("\u221a", "sqrt")


def _value(line: str) -> Number:
    try:
        found = _part(ast.parse(_tidied(line), mode="eval").body)
    except NotThere:
        raise
    except ZeroDivisionError as error:
        raise NotThere(f"{line}: nothing can be divided by zero.") from error
    except (SyntaxError, ValueError, TypeError, OverflowError, RecursionError, MemoryError, ArithmeticError) as error:
        raise NotThere(WRONG) from error
    if isinstance(found, float) and not math.isfinite(found):
        raise NotThere("The result is too large.")
    return found


def _part(node: ast.expr) -> Number:
    match node:
        case ast.Constant(value=int() | float() as value) if not isinstance(value, bool):
            return Fraction(str(value)) if math.isfinite(value) else value
        case ast.UnaryOp(op=ast.USub(), operand=inner):
            return -_part(inner)
        case ast.UnaryOp(op=ast.UAdd(), operand=inner):
            return _part(inner)
        case ast.BinOp(left=left, op=ast.Pow(), right=right):
            return _power(_part(left), _part(right))
        case ast.BinOp(left=left, op=ast.FloorDiv(), right=right):
            return Fraction(math.floor(_part(left) / _part(right)))
        case ast.BinOp(left=left, op=op, right=right) if type(op) in SIMPLE:
            return _small(SIMPLE[type(op)](_part(left), _part(right)))
        case ast.Name(id=name) if name.lower() in NAMES:
            return NAMES[name.lower()]
        case ast.Call(func=ast.Name(id=name), args=given, keywords=[]) if name.lower() in FUNCTIONS:
            values = [one for part in given for one in (_part(x) for x in (
                part.elts if isinstance(part, ast.List | ast.Tuple) else [part]))]  # fmt: skip
            return FUNCTIONS[name.lower()](*values)
    raise NotThere(WRONG)


def _power(base: Number, up: Number) -> Number:
    if isinstance(base, Fraction) and isinstance(up, Fraction) and up.denominator == 1:
        digits = max(len(str(abs(base.numerator))), len(str(base.denominator)))
        if abs(up) * digits > MOST_DIGITS:
            raise NotThere("The result is too large.")
        return Fraction(base ** int(up))
    found = float(base) ** float(up)
    if isinstance(found, complex):
        raise NotThere("This has no real result.")
    return float(found)


def _small(value: Number) -> Number:
    if isinstance(value, Fraction) and value.numerator.bit_length() > MOST_DIGITS * 4:
        raise NotThere("The result is too large.")
    return value


def _shown(value: Number) -> str:
    if isinstance(value, Fraction):
        if value.denominator == 1:
            text = str(value.numerator)
            return text if len(text) <= 60 else f"{text[0]}.{text[1:7]}e+{len(text) - 1} ({len(text)} digits)"
        with localcontext() as context:
            context.prec = 40
            exact = Decimal(value.numerator) / Decimal(value.denominator)
        value = float(value)
        short = format(exact.normalize(), "f") if 1e-6 < abs(exact) < 10**15 else ""
        if short and len(short.replace(".", "").lstrip("-0")) <= 15:
            return short
    text = f"{value:.12g}"
    return f"{text} (rounded)" if not math.isclose(float(text), round(value), abs_tol=0) else text


# --- days


def days(start: str, end: str = "", add: dict[str, int] | None = None, today: date | None = None) -> str:
    """What lies between two days, or which day it is some time later. One day alone is counted from today."""
    first, lines = _day(start), []
    add = {name: count for name, count in (add or {}).items() if count}
    if not end and not add:
        # Small models forget the other day, and then make up a number. An error makes them try again.
        today = today or datetime.now().date()
        if first == today:
            raise NotThere(
                f"Nothing was counted: {dates.named(first)} is today, and the other day is missing. Find out which day "
                "is meant, then call this again with it as the end. Never guess the number of days."
            )
        first, end = today, str(first)
        lines.append("Only one day was given, so this is counted from today.")
    if end:
        last = _day(end)
        count = (last - first).days
        lines.append(f"From {dates.named(first)} to {dates.named(last)}: {_many(abs(count), 'day')}"
                     + (", backwards" if count < 0 else ""))  # fmt: skip
        if abs(count) >= 7:
            weeks, rest = divmod(abs(count), 7)
            lines.append(f"That is {_many(weeks, 'week')}" + (f" and {_many(rest, 'day')}" if rest else ""))
        if abs(count) >= 31:
            lines.append(f"Or {_apart(min(first, last), max(first, last))}")
        low, high = min(first, last), max(first, last)
        working = sum((low + timedelta(one)).weekday() < 5 for one in range(min((high - low).days, 40_000)))
        lines.append(f"Days from Monday to Friday, without the last day: {working}")
    if add:
        try:
            moved = _months(first, add.get("years", 0) * 12 + add.get("months", 0))
            moved += timedelta(days=add.get("days", 0), weeks=add.get("weeks", 0))
        except (ValueError, OverflowError) as error:
            raise NotThere("That day is too far away.") from error
        said = ", ".join(f"{count:+} {name}" for name, count in add.items())
        lines.append(f"{dates.named(first)}, {said}: {dates.named(moved)} ({moved})")
    return "\n".join(lines)


def _day(text: str) -> date:
    try:
        return date.fromisoformat(text.strip()[:10])
    except ValueError as error:
        raise NotThere(f"{text[:40]!r} is no day. Write it as YYYY-MM-DD.") from error


def _months(day: date, count: int) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 + count, 12)
    for last in (day.day, 30, 29, 28):
        try:
            return date(year, month + 1, min(day.day, last))
        except ValueError:
            continue
    raise ValueError


def _apart(first: date, last: date) -> str:
    months = (last.year - first.year) * 12 + last.month - first.month
    if _months(first, months) > last:
        months -= 1
    rest = (last - _months(first, months)).days
    parts = [(months // 12, "year"), (months % 12, "month"), (rest, "day")]
    return ", ".join(_many(count, name) for count, name in parts if count)


def _many(count: int, name: str) -> str:
    return f"{count} {name}{'' if count == 1 else 's'}"
