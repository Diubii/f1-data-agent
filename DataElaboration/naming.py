"""Naming convention of the JSON files exported by the dashboard (web/src/lib/exportName.ts).

    <querySet>_imp<N>_<tools>_<model>[-run<K>].json

- querySet: analytic | standard | test | mixed
- N: improvement number
- tools: alltools | custom | pdf, json, web joined by "-" (e.g. json-web)
- model: agent model id (several joined by "+")
- -run<K> (or the browser's " (K)" suffix): repeated runs of the same setup
"""
import re

PATTERN = re.compile(
    r"^(?P<set>analytic|standard|test|mixed)"
    r"_imp(?P<imp>\d+)"
    r"_(?P<tools>alltools|custom|(?:pdf|json|web)(?:-(?:pdf|json|web))*)"
    r"_(?P<model>.+?)"
    r"(?:-run(?P<run>\d+)| \((?P<copy>\d+)\))?$"
)


def parse_name(stem):
    """Returns {set, imp, tools, model, run} for a file stem, or None if it does not follow the convention."""
    match = PATTERN.match(stem)
    if not match:
        return None
    run = match.group("run") or match.group("copy")
    return {
        "set": match.group("set"),
        "imp": int(match.group("imp")),
        "tools": match.group("tools"),
        "model": match.group("model"),
        "run": int(run) if run else None,
    }
