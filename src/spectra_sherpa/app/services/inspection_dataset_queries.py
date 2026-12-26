"""Bounded summaries of recorded attributes, without a row or spectrum export."""

import math
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from numbers import Real


def numeric(value):
    return isinstance(value, Real) and not isinstance(value, bool) and math.isfinite(float(value))


def _identity_key(value):
    # CSV inference can render a protected identifier as 101, "101" or 101.0.
    text = str(value).strip()
    try:
        number = Decimal(text)
        if number.is_finite():
            return number
    except InvalidOperation:
        pass
    return text


def protected_keys(table, disclosure, missing):
    return {
        _identity_key(value)
        for name, column in table.items()
        if disclosure.kind(name) != "open"
        for value in column
        if not missing(value)
    }


def aliases_protected(values, protected):
    return bool(protected) and any(_identity_key(v) in protected for v in values)


def summary(table, arguments, disclosure, missing):
    from spectra_sherpa.app.services.inspection_bridge import InspectionRefused

    left, right = arguments.group_by, arguments.column
    if left == right or any(k not in table or disclosure.kind(k) == "withheld" for k in (left, right)):
        raise InspectionRefused("invalid_arguments")
    numeric_query = arguments.question == "summary"
    if numeric_query and disclosure.kind(right) != "open":
        raise InspectionRefused("disclosure_denied")
    # An open alias of a protected column must not disclose its identifiers.
    # Never pass a protected numeric column through a numerical aggregate.
    open_fields = [k for k in (left, right) if disclosure.kind(k) == "open"]
    protected = protected_keys(table, disclosure, missing)
    if any(aliases_protected(table[k], protected) for k in open_fields):
        raise InspectionRefused("disclosure_denied")
    rows = defaultdict(list)
    skipped = 0
    for key, value in zip(table[left], table[right], strict=True):
        if missing(key) or missing(value):
            skipped += 1
            continue
        if numeric_query and not numeric(value):
            raise InspectionRefused("invalid_arguments")
        rows[str(key)].append(value)
    if not numeric_query and any(n < 3 for n in Counter(str(v) for group in rows.values() for v in group).values()):
        raise InspectionRefused("invalid_arguments")
    # No singleton queries, unbounded tables, or predicates for extracting individual observations.
    if not rows or len(rows) > 32 or any(len(group) < 3 for group in rows.values()):
        raise InspectionRefused("invalid_arguments")
    result = []
    cells = 0
    for key, values in sorted(rows.items()):
        item = {"group": disclosure.value(left, key), "count": len(values)}
        if numeric_query:
            mean = math.fsum(float(x) / len(values) for x in values)
            item.update(mean=mean, minimum=float(min(values)), maximum=float(max(values)))
        else:
            counts = Counter(map(str, values))
            cells += len(counts)
            if cells > 128:
                raise InspectionRefused("catalog_limit")
            item["counts"] = [{"value": disclosure.value(right, v), "count": n} for v, n in sorted(counts.items())]
        result.append(item)
    return {
        "group_by": left,
        "column": right,
        "question": arguments.question,
        "groups": result,
        "missing_pairs": skipped,
        "population": "All file rows with both fields recorded, before workflow selection.",
    }
