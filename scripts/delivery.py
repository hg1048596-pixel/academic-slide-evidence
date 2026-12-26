"""Check slide-level density, evidence furniture, timing and change history."""

from __future__ import annotations
import re
from unicodedata import normalize
from package import Package, readxml, NS


def counts(s):
    cjk = len(re.findall(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]", s))
    words = len(re.findall(r"[a-zA-Z0-9]+(?:['’.,-][a-zA-Z0-9]+)*", s))
    return cjk, words


def limit(key, order, plan, txt, patterns, fallback):
    matches = [m.group(0) for p in patterns for m in re.finditer(p, txt, flags=re.I)]
    for val in [order.get(key), *matches, plan.get(key)]:
        if val is None:
            continue
        match = re.search(r"\d+", str(val))
        if match and int(match[0]) > 0:
            num = int(match[0])
            if re.search(r"\bunder\s|fewer than|少于", str(val), re.I):
                num -= 1
            return num, True
    return fallback, False


def density(plan, order, text, records, issues, warnings):
    txt = text + " " + str(order.get("must", ""))
    cjk, hc = limit(
        "max_cjk_per_bullet",
        order,
        plan,
        txt,
        [r"(?:单条|每条|每点|每项|每句).{0,9}?(\d+)\s*个?汉?字"],
        45,
    )
    en, he = limit(
        "max_words_per_bullet",
        order,
        plan,
        txt,
        [
            r"(?:under|fewer than|at most|up to|limit|≤|最多|不超过)\s*(\d+)\s*(?:English )?(?:words|英文词)",
            r"(\d+) words? per (?:bullet|item)",
        ],
        25,
    )
    nlim, hn = limit("max_bullets", order, plan, txt, [r"(?:at most|up to|≤)\s*(\d+) bullets"], 5)
    for slide, row in zip(plan["slides"], records):
        n = row["slide"]
        items = []
        for b in slide.get("blocks", [{"text": slide.get("body", [])}]):
            if "text" not in b:
                continue
            seq = b["text"] if isinstance(b["text"], list) else [b["text"]]
            for t in seq:
                value = t.get("text", "") if isinstance(t, dict) else t
                items.extend(line for line in str(value).splitlines() if line.strip())
        units = [counts(s) for s in items]
        if len(units) > nlim:
            (issues if hn else warnings).append(
                f"p{n}: {len(units)} blocks/lines, target {nlim}. Consider moving detail to the notes."
            )
        for j, (han, words) in enumerate(units, 1):
            for size, cap, unit, hard in [(han, cjk, "CJK characters", hc), (words, en, "words", he)]:
                if size > cap:
                    (issues if hard else warnings).append(
                        f"p{n} item {j}: {size} {unit} exceeds {cap}. Keep the comparison and move detail to notes."
                    )
        script = row["notes"].split("\n\n")[0]
        ch, words = counts(script)
        est = round(ch / 3.5 + words / 2.2, 1)
        row["density"] = {
            "items": len(items),
            "counts_cjk_words": units,
            "limits": [cjk, en],
            "speech_seconds_estimate": est,
            "estimated_rate": "3.5 CJK characters or 2.2 Latin words per second, pauses excluded",
            "body_checked": row["action"] in ("new", "reflow"),
        }
        if est > 1.12 * row["seconds"] or (est < row["seconds"] * 0.4 and row["seconds"] > 20):
            warnings.append(
                f"p{n}: estimated speech {est}s vs allocated {row['seconds']}s. Check pace and pauses."
            )


def pack(s):
    return "".join(normalize("NFKC", str(s)).casefold().split())


def verify_delivery(pptx, plan, rows, exported, issues, warnings):
    fac = Package(pptx)
    sc = {pg["page"]: pg for pg in exported.get("inspection", [])}
    out = []
    for p, row, part in zip(plan["slides"], rows, fac.slides):
        n = row["slide"]
        spec = p.get("furniture", {})
        info = sc.get(n, {})
        lines = info.pop("delivery_lines", [])
        raw = pack("".join(lines))
        layout = fac.linked(part, "slideLayout")
        master = fac.linked(layout, "slideMaster") if layout else None
        effective = [part] + [v for v in [layout, master] if v]
        fields = []
        for name in effective:
            for sp in readxml(fac.data[name]).findall(".//p:sp", NS):
                if name != part and sp.find(".//p:ph", NS) is not None:
                    continue
                fields += sp.findall(".//a:fld[@type='slidenum']", NS)
        generated = {o.get("furniture"): o for o in row["objects"] if o.get("furniture")}
        source = pack(generated.get("source", {}).get("text") or spec.get("source_line", ""))
        footer = pack(spec.get("footer_text", ""))
        label = str(int(fac.pres.get("firstSlideNum", "1")) + n - 1)
        tests = {}
        if spec.get("visible_sources"):
            tests["source"] = source in raw if source and lines else None
        if footer:
            tests["single_footer"] = raw.count(footer) == 1 if lines else None
        if spec.get("page_numbers"):
            tests["slide_number_field"] = len(fields) == 1
            tests["page_number_shown"] = any(pack(s) == label for s in lines) if lines else None
        for key, val in tests.items():
            message = f"p{n}: check {key} in PDF and slide, layout and master. Respect protected pages."
            if val is False:
                issues.append(message)
            if val is None:
                warnings.append(message)
        out.append(dict(slide=n, requested=spec, observed=tests, number_fields=len(fields)))
    return out
