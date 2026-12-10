"""Arithmetic tools: the agent adds, averages, multiplies and divides figures here instead of doing it in its head.

Small models add up long lists of counts wrongly; these tools always run, whatever the data source.
"""

from __future__ import annotations

import math
import re

from langchain_core.tools import tool
from pydantic import BaseModel, ConfigDict, Field

NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
HOW_TO = (
    "numbers must be the figures themselves, copied from the tool results: this tool does not read any data, "
    "so get the figures from the other tools first, then pass them here."
)


Figures = list[float | str] | str | float


class NumbersArgs(BaseModel):
    # Small models also pass the figures as separate arguments (a=4, b=5, c=5): accept them.
    model_config = ConfigDict(extra="allow")
    numbers: Figures | None = Field(None, description="Every figure, copied from the tool results.")


class DivArgs(BaseModel):
    model_config = ConfigDict(extra="allow")
    dividend: float | str | None = Field(None, description="The number to divide (the part, for a share), copied from a tool result.")
    divisor: float | str | None = Field(None, description="The number to divide by (the whole, for a share), copied from a tool result.")


# Filters a model copies from a data tool call (div(season=2026, …)): never figures to compute on.
DATA_ARGS = {"season", "team", "grand_prix", "reason_category", "component", "group_by", "session_name",
             "session_key", "path", "page", "driver"}


def _extra_figures(extra: dict) -> list:
    """Figures given as other arguments (a=4, b=5), in their order, leaving out data filters."""
    return [v for k, v in extra.items() if k.lower() not in DATA_ARGS and isinstance(v, (int, float, str, list))]


def _figures(numbers: Figures | None, extra: dict) -> Figures | None:
    """`numbers`, or else the figures given as other arguments."""
    return numbers if numbers is not None else _extra_figures(extra) or None


def _fmt(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.4f}".rstrip("0").rstrip(".")


def _parse(numbers: Figures) -> list[float] | None:
    """The figures to compute on. Small models also pass "4, 5, 5" or ["4", "5"]: read the numbers in them.
    None when there is not a single number (e.g. the name of another tool)."""
    items = numbers if isinstance(numbers, list) else [numbers]
    values = [float(n) for item in items for n in NUMBER.findall(str(item))]
    return values or None


@tool("sum", args_schema=NumbersArgs)
def sum_numbers(numbers: Figures | None = None, **extra: object) -> str:
    """The total of a list of numbers: pass every figure to add.

    It does not read any data: get the figures from the other tools first. Use it whenever an answer needs an
    addition, instead of adding by hand."""
    numbers = _figures(numbers, extra)
    values = _parse(numbers) if numbers is not None else None
    if values is None:
        return f"No numbers to add in {numbers!r}: {HOW_TO}"
    return f"Sum of {len(values)} numbers: {' + '.join(_fmt(n) for n in values)} = {_fmt(sum(values))}"


@tool("avg", args_schema=NumbersArgs)
def avg_numbers(numbers: Figures | None = None, **extra: object) -> str:
    """The mean (average) of a list of numbers: pass every figure.

    It does not read any data: get the figures from the other tools first. Use it whenever an answer needs an
    average, instead of computing it by hand."""
    numbers = _figures(numbers, extra)
    values = _parse(numbers) if numbers is not None else None
    if values is None:
        return f"No numbers to average in {numbers!r}: {HOW_TO}"
    terms = " + ".join(_fmt(n) for n in values)
    return f"Average of {len(values)} numbers: ({terms}) / {len(values)} = {_fmt(sum(values) / len(values))}"


@tool("mul", args_schema=NumbersArgs)
def mul_numbers(numbers: Figures | None = None, **extra: object) -> str:
    """The product of a list of numbers: pass every figure to multiply.

    It does not read any data: get the figures from the other tools first. Use it whenever an answer needs a
    multiplication (e.g. a share times a total, a percentage), instead of multiplying by hand."""
    numbers = _figures(numbers, extra)
    values = _parse(numbers) if numbers is not None else None
    if values is None:
        return f"No numbers to multiply in {numbers!r}: {HOW_TO}"
    return f"Product of {len(values)} numbers: {' × '.join(_fmt(n) for n in values)} = {_fmt(math.prod(values))}"


def _one(value: float | str) -> float | None:
    """A single figure, also when given as text ("81.4") or a one-item list."""
    values = _parse(value if not isinstance(value, list) else value[:1])
    return values[0] if values else None


@tool("div", args_schema=DivArgs)
def div_numbers(dividend: float | str | None = None, divisor: float | str | None = None, **extra: object) -> str:
    """The quotient of two numbers: dividend / divisor.

    It does not read any data: get the figures from the other tools first. Use it whenever an answer needs a
    division (a ratio, a share, a rate, a percentage), instead of dividing by hand."""
    if dividend is None or divisor is None:
        # Given as other arguments (a=…, b=…): the first is the dividend, the second the divisor.
        rest = [v for v in _extra_figures(extra) if not isinstance(v, list)]
        if dividend is None and rest:
            dividend = rest.pop(0)
        if divisor is None and rest:
            divisor = rest.pop(0)
    a = _one(dividend) if dividend is not None else None
    b = _one(divisor) if divisor is not None else None
    if a is None or b is None:
        return (
            f"No number in dividend={dividend!r} or divisor={divisor!r}: pass the two figures themselves, "
            "the dividend and the divisor copied from the tool results. This tool does not read any data, so get the figures from the other tools first."
        )
    if b == 0:
        return f"Cannot divide {_fmt(a)} by 0."
    return f"Quotient: {_fmt(a)} / {_fmt(b)} = {_fmt(a / b)}"


MATH_TOOLS = [sum_numbers, avg_numbers, mul_numbers, div_numbers]
