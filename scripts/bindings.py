"""Audit a native table/chart using source cells or short, literal source excerpts."""

import re
from collections import defaultdict
from evidence import listed, tokens, key


def address(i, j):
    col = ""
    while j:
        j, digit = divmod(j - 1, 26)
        col = chr(65 + digit) + col
    return col + str(i)


def normal(x):
    return x.strip().replace("−", "-").replace("％", "%")


def inferred_rows(refs, ev, width):
    # Only combine siblings that are part of the same cited numeric-index JSON array.
    grouped = defaultdict(dict)
    for ref in refs:
        r = ev.lookup(ref)
        if not ev.scientific(r):
            continue
        base, _, k = r["locator"].rpartition("/")
        if r["path"].lower().endswith(".json") and k.isdecimal():
            grouped[(r["path"], base)][int(k)] = r
    by_label = defaultdict(list)
    for cells in grouped.values():
        if set(cells) == set(range(width)):
            by_label[normal(cells[0]["text"])].append(cells)
    return by_label


def audit_matrix(block, obj, refs, ev, n, issues, warnings):
    """All cell addresses refer to the output matrix, including its header and label column."""
    rows = obj["rows"]
    by_label = inferred_rows(refs, ev, len(rows[0]))
    explicit = dict(block.get("cell_refs", {}))
    report = obj["cell_bindings"] = {}
    unverified = []
    for i, row in enumerate(rows, 1):
        source_rows = by_label.get(normal(row[0]), [])
        for j, value in enumerate(row, 1):
            addr = address(i, j)
            nums = tokens(value)
            if addr in explicit:
                ref = explicit.pop(addr)
                src = ev.lookup(ref)
                exact = ref.get("quote", src["text"]) if isinstance(ref, dict) else src["text"]
                method = "explicit"
            elif (
                i > 1 and j > 1 and nums and len(source_rows) == 1 and not block.get("reordered_columns")
            ):
                src = source_rows[0][j - 1]
                ref, exact, method = src["id"], src["text"], "same row label and column position"
            else:
                if i > 1 and j > 1 and nums:
                    unverified.append(addr)
                continue
            ev.cite([ref], n)
            same = normal(value) == normal(exact)
            # A short excerpt can include group and unit. Do not match a number anywhere
            # on the source page. Its complete numeric sequence must match this cell.
            if (
                method == "explicit"
                and nums
                and re.fullmatch(r"[+−-]?\d+(?:\.\d+)?(?:[eE][+\-]?\d+)?%?", value.strip())
            ):
                same = [key(x) for x in nums] == [key(x) for x in tokens(exact)]
            passed = ev.scientific(src) and same
            report[addr] = dict(
                id=src["id"],
                row_label=row[0],
                column=rows[0][j - 1],
                value=value,
                method=method,
                matches=passed,
            )
            if not passed:
                issues.append(
                    f"p{n} {obj['name']} {addr}: cell does not match its source {src['id']}. Check label, column, sign and precision."
                )
    if explicit:
        raise ValueError("Cell outside matrix: " + str(list(explicit)))
    if unverified:
        warnings.append(
            f"p{n} {obj['name']}: group-level number matches only for {unverified[:16]}. Check row and column assignments or supply cell_refs."
        )
    unit = block.get("unit_ref")
    candidates = []
    if unit:
        r = ev.lookup(unit)
        actual = unit.get("quote", r["text"]) if isinstance(unit, dict) else r["text"]
        if not ev.scientific(r):
            issues.append(f"p{n}: unit reference is not scientific evidence")
        candidates.append(normal(actual))
    else:
        for ref in refs:
            r = ev.lookup(ref)
            if ev.scientific(r) and r["locator"].rsplit("/", 1)[-1].lower() in ("单位", "unit", "units"):
                candidates.append(normal(r["text"]))
    if len(set(candidates)) == 1 and candidates[0]:
        u = candidates[0]
        label = normal(" ".join(rows[0]) + " " + block.get("caption", ""))
        found = bool(re.search(r"(?<![A-Za-zµμ])" + re.escape(u) + r"(?![A-Za-z])", label))
        obj["unit_check"] = dict(expected=u, visible_in_header_or_caption=found)
        if not found:
            msg = f"p{n} {obj['name']}: source unit {u!r} not in header or caption. Check units and explain any conversion."
            (issues if unit or re.search(r"°[CFK]|℃|℉", label) else warnings).append(msg)


def include_cell_refs(block, refs):
    return list(refs) + list(block.get("cell_refs", {}).values()) + listed(block.get("unit_ref"))
