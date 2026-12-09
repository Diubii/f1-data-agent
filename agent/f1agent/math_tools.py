"""Arithmetic tools: the agent adds, averages, multiplies and divides figures here instead of doing it in its head.

Small models add up long lists of counts wrongly; these tools always run, whatever the data source.
"""

from __future__ import annotations

import math
import re

from langchain_core.tools import tool

NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
HOW_TO = (
    "numbers must be the figures themselves, e.g. [4, 5, 3]: this tool does not read any data, "
    "so get the figures from the other tools first, then pass them here."
)


def _fmt(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.4f}".rstrip("0").rstrip(".")


def _parse(numbers: list[float | str] | str | float) -> list[float] | None:
    """The figures to compute on. Small models also pass "4, 5, 5" or ["4", "5"]: read the numbers in them.
    None when there is not a single number (e.g. the name of another tool)."""
    items = numbers if isinstance(numbers, list) else [numbers]
    values = [float(n) for item in items for n in NUMBER.findall(str(item))]
    return values or None


@tool("sum")
def sum_numbers(numbers: list[float | str] | str | float) -> str:
    """The total of a list of numbers: pass every figure to add, e.g. [4, 5, 3].

    It does not read any data: get the figures from the other tools first. Use it whenever an answer needs an
    addition, instead of adding by hand."""
    values = _parse(numbers)
    if values is None:
        return f"No numbers to add in {numbers!r}: {HOW_TO}"
    return f"Sum of {len(values)} numbers: {' + '.join(_fmt(n) for n in values)} = {_fmt(sum(values))}"


@tool("avg")
def avg_numbers(numbers: list[float | str] | str | float) -> str:
    """The mean (average) of a list of numbers: pass every figure, e.g. [4, 5, 3].

    It does not read any data: get the figures from the other tools first. Use it whenever an answer needs an
    average, instead of computing it by hand."""
    values = _parse(numbers)
    if values is None:
        return f"No numbers to average in {numbers!r}: {HOW_TO}"
    terms = " + ".join(_fmt(n) for n in values)
    return f"Average of {len(values)} numbers: ({terms}) / {len(values)} = {_fmt(sum(values) / len(values))}"


@tool("mul")
def mul_numbers(numbers: list[float | str] | str | float) -> str:
    """The product of a list of numbers: pass every figure to multiply, e.g. [2.5, 4].

    It does not read any data: get the figures from the other tools first. Use it whenever an answer needs a
    multiplication (e.g. a share times a total, a percentage), instead of multiplying by hand."""
    values = _parse(numbers)
    if values is None:
        return f"No numbers to multiply in {numbers!r}: {HOW_TO}"
    return f"Product of {len(values)} numbers: {' × '.join(_fmt(n) for n in values)} = {_fmt(math.prod(values))}"


def _one(value: float | str) -> float | None:
    """A single figure, also when given as text ("81.4") or a one-item list."""
    values = _parse(value if not isinstance(value, list) else value[:1])
    return values[0] if values else None


@tool("div")
def div_numbers(dividend: float | str, divisor: float | str) -> str:
    """The quotient of two numbers: dividend / divisor, e.g. dividend=33, divisor=12.

    It does not read any data: get the figures from the other tools first. Use it whenever an answer needs a
    division (a ratio, a share, a rate, a percentage), instead of dividing by hand."""
    a, b = _one(dividend), _one(divisor)
    if a is None or b is None:
        return (
            f"No number in dividend={dividend!r} or divisor={divisor!r}: pass the two figures themselves, e.g. "
            "dividend=33, divisor=12. This tool does not read any data, so get the figures from the other tools first."
        )
    if b == 0:
        return f"Cannot divide {_fmt(a)} by 0."
    return f"Quotient: {_fmt(a)} / {_fmt(b)} = {_fmt(a / b)}"


MATH_TOOLS = [sum_numbers, avg_numbers, mul_numbers, div_numbers]
