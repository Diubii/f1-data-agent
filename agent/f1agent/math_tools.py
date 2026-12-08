"""Arithmetic tools: the agent adds and averages figures here instead of doing it in its head.

Small models add up long lists of counts wrongly; these tools always run, whatever the data source.
"""

from __future__ import annotations

from langchain_core.tools import tool


def _fmt(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.4f}".rstrip("0").rstrip(".")


@tool("sum")
def sum_numbers(numbers: list[float]) -> str:
    """The total of a list of numbers: pass every figure to add, e.g. [4, 5, 3].

    Use it whenever an answer needs an addition, instead of adding by hand."""
    if not numbers:
        return "No numbers given: pass the figures to add, e.g. [4, 5, 3]."
    terms = " + ".join(_fmt(n) for n in numbers)
    return f"Sum of {len(numbers)} numbers: {terms} = {_fmt(sum(numbers))}"


@tool("avg")
def avg_numbers(numbers: list[float]) -> str:
    """The mean (average) of a list of numbers: pass every figure, e.g. [4, 5, 3].

    Use it whenever an answer needs an average, instead of computing it by hand."""
    if not numbers:
        return "No numbers given: pass the figures to average, e.g. [4, 5, 3]."
    total = sum(numbers)
    return f"Average of {len(numbers)} numbers: ({' + '.join(_fmt(n) for n in numbers)}) / {len(numbers)} = {_fmt(total / len(numbers))}"


MATH_TOOLS = [sum_numbers, avg_numbers]
