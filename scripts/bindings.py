"""Audit native tables/charts against cited cells, preserving identifiers, units and precision."""

import re
from collections import defaultdict

from evidence import key, listed, tokens


def address(i, j):
    col = ""
    while j:
        j, digit = divmod(j - 1, 26)
        col = chr(65 + digit) + col
    return col + str(i)


def normal(x):
    # Restrict folding to documented glyph equivalents. V != mV and M != m.
    return x.strip().translate(str.maketrans({"−": "-", "％": "%", "℃": "°C", "℉": "°F", "µ": "μ"}))


def inferred_rows(refs, ev, width):
    """Preserve source table identity when resolving a row or its sibling header."""
    grouped = defaultdict(dict)
    for ref in refs:
        r = ev.lookup(ref)
        if not ev.scientific(r):
            continue
        base, _, k = r["locator"].rpartition("/")
        if r["path"].lower().endswith(".json") and k.isdecimal():
            grouped[(r["path"], base)][int(k)] = r
    by_label, headers = defaultdict(list), {}
    for (path, base), cells in grouped.items():
        parent, _, field = base.rpartition("/")
        if field.casefold() in {"columns", "column_names", "headers", "header", "列", "列名", "表头"}:
            if set(cells) == set(range(width)):
                headers[path, parent] = cells
        elif set(cells) == set(range(width)):
            by_label[normal(cells[0]["text"])].append((path, base, cells))
    return by_label, headers


def identity(title, unit):
    """Prefer exact labels. Otherwise use independent group codes and ordered contrasts."""
    label = normal(title)
    if unit:
        label = re.sub(r"[（(\[]\s*" + re.escape(unit) + r"\s*[)）\]]", "", label)
    label = re.sub(r"\s*([-−/])\s*", r"\1", label).strip()
    codes = re.findall(r"(?<![a-zA-Z0-9])(?:[A-Z]\d*)(?:[-/][A-Z]\d*)*(?![a-zA-Z0-9])", label)
    return label, (codes[0] if len(codes) == 1 else None)


def column_order(titles, heads, unit, n, name, issues, warnings):
    source = {k: identity(r["text"], unit) for k, r in heads.items() if k}
    order = {}
    for j, title in enumerate(titles[1:], 1):
        label, code = identity(title, unit)
        hits = [k for k, (s, _) in source.items() if s == label]
        if not hits and code:
            hits = [k for k, (_, c) in source.items() if code == c]
        if len(hits) == 1:
            order[j] = hits[0]
        elif code and any(
            c and ("-" in c or "/" in c) and c != code and sorted(c) == sorted(code)
            for _, c in source.values()
        ):
            issues.append(
                f"p{n} {name}: reversed comparison in {title!r}. Check source order and sign."
            )
        else:
            warnings.append(
                f"p{n} {name}: verify group label and comparison for {title!r} against source."
            )
    if len(set(order.values())) != len(order):
        issues.append(f"p{n} {name}: duplicate source column identities. Check series labels.")
    return order


def unit_conflicts(text, unit):
    # Limit automatic conflicts to unit families with unambiguous scale/temperature changes.
    if unit in ("°C", "°F", "°K"):
        return sorted(set(re.findall(r"°[CFK]", text)) - {unit})
    si = re.fullmatch(r"[fpnumkMGμ]?(V|W|Hz|Pa|mol|J)", unit)
    if not si:
        return []
    pattern = r"(?<![A-Za-zμ])[fpnumkMGμ]?" + si[1] + r"(?![A-Za-zμ])"
    return sorted(set(re.findall(pattern, text)) - {unit})


def check_unit(block, obj, refs, ev, n, issues, warnings):
    unit = block.get("unit_ref")
    choices = set()
    if unit:
        r = ev.lookup(unit)
        actual = unit.get("quote", r["text"]) if isinstance(unit, dict) else r["text"]
        if not ev.scientific(r):
            issues.append(f"p{n}: unit reference is not scientific evidence")
        else:
            choices.add(normal(actual))
    else:
        for ref in refs:
            r = ev.lookup(ref)
            if ev.scientific(r) and r["locator"].rsplit("/", 1)[-1].lower() in (
                "单位",
                "unit",
                "units",
            ):
                choices.add(normal(r["text"]))
    if len(choices) != 1 or not next(iter(choices)):
        return ""
    u = next(iter(choices))
    label = normal(" ".join(obj["rows"][0]) + " " + block.get("caption", ""))
    found = bool(re.search(r"(?<![A-Za-zμ])" + re.escape(u) + r"(?![A-Za-zμ])", label))
    obj["unit_check"] = {"expected": u, "visible_in_header_or_caption": found}
    conflicts = unit_conflicts(label, u)
    if conflicts and found:
        issues.append(
            f"p{n} {obj['name']}: mixed units {conflicts} alongside source unit {u!r}. Verify column scales."
        )
    if not found:
        msg = f"p{n} {obj['name']}: source unit {u!r} not in header or caption. Check units and explain any conversion."
        (
            issues
            if unit
            or re.search(r"°[CFK]|(?<![A-Za-z])[fpnumkMGμ]?(?:V|A|W|Hz|Pa|m|g|L)(?![A-Za-z])", label)
            else warnings
        ).append(msg)
    return u


def cell_matches(value, exact, explicit, unit):
    shown, raw = normal(value), normal(exact)
    if shown == raw:
        return True
    # A suffix can be added only with a cited, identical unit. Never drop digits or scale.
    if unit and unit not in {"%", "‰"} and shown.endswith(unit):
        shown = shown[: -len(unit)].rstrip()
        if shown == raw:
            return bool(tokens(raw))
    if explicit and unit_conflicts(raw, unit):
        return False
    if explicit and re.fullmatch(r"[+\-]?\d+(?:\.\d+)?(?:[eE][+\-]?\d+)?%?", shown):
        return [key(x) for x in tokens(shown)] == [key(x) for x in tokens(raw)]
    return False


def audit_matrix(block, obj, refs, ev, n, issues, warnings):
    """All cell addresses refer to the output matrix, including its header and label column."""
    rows = obj["rows"]
    by_label, headers = inferred_rows(refs, ev, len(rows[0]))
    unit = check_unit(block, obj, refs, ev, n, issues, warnings)
    explicit = dict(block.get("cell_refs", {}))
    report = obj["cell_bindings"] = {}
    unverified = []
    orders = {}
    for i, row in enumerate(rows, 1):
        source_rows = by_label.get(normal(row[0]), [])
        cells, order, heads = {}, {}, {}
        if i > 1 and len(source_rows) == 1:
            path, base, cells = source_rows[0]
            keypair = max(
                (k for k in headers if k[0] == path and base.startswith(k[1] + "/")),
                key=lambda k: len(k[1]),
                default=None,
            )
            if keypair:
                heads = headers[keypair]
                if keypair not in orders:
                    orders[keypair] = column_order(
                        rows[0], heads, unit, n, obj["name"], issues, warnings
                    )
                order = orders[keypair]
        for j, value in enumerate(row, 1):
            addr = address(i, j)
            nums = tokens(value)
            source_col = order.get(j - 1, j - 1)
            bound = i > 1 and j > 1 and j - 1 in order
            if addr in explicit:
                ref = explicit.pop(addr)
                src = ev.lookup(ref)
                exact = ref.get("quote", src["text"]) if isinstance(ref, dict) else src["text"]
                method = "explicit"
            elif i > 1 and j > 1 and nums and cells and (bound or not block.get("reordered_columns")):
                src = cells[source_col]
                ref, exact = src["id"], src["text"]
                method = "row and header identity" if bound else "same row label and column position"
            else:
                if i > 1 and j > 1 and nums:
                    unverified.append(addr)
                continue
            ev.cite([ref], n)
            passed = ev.scientific(src) and cell_matches(value, exact, method == "explicit", unit)
            if bound and method == "explicit" and nums:
                passed = passed and cell_matches(value, cells[source_col]["text"], False, unit)
                if src in cells.values():
                    passed = passed and src["id"] == cells[source_col]["id"]
            report[addr] = {
                "id": src["id"],
                "row_label": row[0],
                "column": rows[0][j - 1],
                "value": value,
                "method": method,
                "matches": passed,
            }
            if bound:
                report[addr].update(
                    source_header=heads[source_col]["text"],
                    header_id=heads[source_col]["id"],
                    source_cell=cells[source_col]["id"],
                )
            if not passed:
                issues.append(
                    f"p{n} {obj['name']} {addr}: cell does not match its source {src['id']}. Check label, column, unit, sign and precision."
                )
    if explicit:
        raise ValueError("Cell outside matrix: " + str(list(explicit)))
    if unverified:
        warnings.append(
            f"p{n} {obj['name']}: group-level number matches only for {unverified[:16]}. Check row and column assignments or supply cell_refs."
        )


def include_cell_refs(block, refs):
    return list(refs) + list(block.get("cell_refs", {}).values()) + listed(block.get("unit_ref"))
