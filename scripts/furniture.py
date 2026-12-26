"""Resolve requested running matter against template objects, then reserve its footprint."""

import re
from uuid import NAMESPACE_URL, uuid5

from evidence import listed
from package import NS, q, readxml
from visuals import width


def prepare(plan, job, task_text):
    """Explicit flags and page exceptions support work orders with unusual wording."""
    instructions = "\n".join(
        [task_text]
        + [str(v) for k in ("must", "source_rule", "requirements") for v in listed(job.get(k))]
    ).lower()
    instructions = re.sub(r"[ \t]+", " ", instructions)
    locator = (
        r"(?:source (?:line|locator|reference)|(?:on[- ]slide|visible) (?:source|citation)"
        r"|(?:show|display) (?:a |the )?(?:short )?(?:source|citation)"
        r"|(?:sources?|citations?).{0,15}on (?:each |every |the )?slides?\b"
        r"|(?:页内|页底|幻灯片上|每页|页面上?)[^，。；;]{0,12}(?:来源|出处|短引|文献定位)"
        r"|可见(?:的)?(?:来源|出处)|(?:来源|出处).{0,6}(?:可见|显示在页))"
    )
    numbering = r"(?:\b(?:page|slide) number(?:s|ing)?\b|页码|幻灯片编号)"
    rules = {"visible_sources": locator, "page_numbers": numbering, "footer": r"(?:footer|页脚)"}
    cover = r"(?:cover|title slide|封面|首页)"
    final = r"(?:last slide|final slide|末页|尾页)"
    negative = (
        r"(?:\bno\b|omit|hide|without|do not (?:show|add|include)"
        r"|(?:不要|不得|禁止|不|免|无需)(?:另加|新增|增添|添加|显示|标注|保留|加|标|编)?|取消)"
    )
    skip = {
        key: set(listed(job.get(key + "_except")) + listed(plan.get(key + "_except")))
        for key in ("source", "number", "footer")
    }
    skip_rows = [(1, cover), (len(plan["slides"]), final)]
    if re.search(r"(?:封面|首页)(?:不|免|无需)编号", instructions):
        skip["number"].add(1)
    positive, forbidden = {}, {}
    clauses = re.split(r"[.;!?。；！？\n]", instructions)
    for key, label in rules.items():
        positive[key] = bool(re.search(label, instructions))
        forbidden[key] = False
        for clause in clauses:
            if not re.search(label, clause):
                continue
            local = False
            for page, where in skip_rows:
                if (
                    re.search(r"(?:except(?: on)?|excluding|除|跳过)\s*(?:the )?" + where, clause)
                    or re.search(where + r"(?:除外|.{0,5}" + negative + r".{0,8}" + label + r")", clause)
                    or re.search(negative + r".{0,8}" + label + r" (?:on|for) (?:the )?" + where, clause)
                ):
                    skip[
                        {"visible_sources": "source", "page_numbers": "number", "footer": "footer"}[key]
                    ].add(page)
                    local = True
            joint = r"(?:(?:页脚|页码|footer[s]?|(?:page|slide) numbers?)\s*(?:[、/]|和|与|及|或|and|or)\s*)?"
            if not local and re.search(
                negative + r"(?:\s+(?:any|a|the|visible|dynamic|extra))?\s*" + joint + label, clause
            ):
                forbidden[key] = True
    if re.search(
        r"(?:sources?|citations?|references?) (?:in )?(?:the )?(?:speaker )?notes only|(?:仅|只).{0,5}备注.{0,6}(?:来源|出处)",
        instructions,
    ):
        forbidden["visible_sources"] = True
    for i, p in enumerate(plan["slides"], 1):
        opts = {**job, **plan, **p}
        label = str(p.get("source_line") or "").strip()
        footer = opts.get("footer_text") or ""
        p["furniture"] = {
            "visible_sources": bool(
                opts.get("visible_sources", bool(label) or positive["visible_sources"])
            )
            and not forbidden["visible_sources"]
            and i not in skip["source"],
            "page_numbers": bool(opts.get("page_numbers", positive["page_numbers"]))
            and not forbidden["page_numbers"]
            and i not in skip["number"],
            "footer_text": str(footer).strip()
            if not forbidden["footer"] and i not in skip["footer"]
            else "",
            "source_line": label,
        }


def as_field(sp, n):
    """OOXML field with a cached value for readers that don't refresh slide numbers."""
    run = sp.find("p:txBody/a:p/a:r", NS)
    run.tag = q("a:fld")
    run.set("id", "{" + str(uuid5(NAMESPACE_URL, f"ppt/slides/slide{n}.xml/sldNum")).upper() + "}")
    run.set("type", "slidenum")


def norm(value):
    return " ".join(str(value).lower().split())


def layout_items(deck, layout, master, page, n, style, ev, blocks, issues):
    """Return [(kind, block, slot, box)], any explicit number box and usable content bottom."""
    spec = page.get("furniture", {})
    footer = spec.get("footer_text")
    number = spec.get("page_numbers")
    visible = spec.get("visible_sources")
    w, h = deck.wh
    if not (footer or number or visible):
        return [], None, h
    masters = [] if not master or layout.get("show_master") in ("0", "false") else [master]
    effective = [layout] + masters
    fixed = [x for part in effective for x in part.get("fixed", [])]
    extras = page.get("extras", [])
    obstacles = [x["box_pt"] for x in fixed if x.get("box_pt") and x["box_pt"][3] < 0.45 * h]
    obstacles += [x["box"] for x in extras + blocks if x.get("box")]
    present = [norm(x.get("text", "")) for x in fixed + extras]
    slots = layout["slots"]
    occupied = {b.get("slot") for b in blocks + extras}
    geometry = [
        s["box_pt"] for s in slots if s.get("box_pt") and s["type"] not in ("dt", "ftr", "sldNum", "hdr")
    ]
    left = min([b[0] for b in geometry] or [0.05 * w])
    right = max([b[0] + b[2] for b in geometry] or [0.95 * w])
    if not (0 <= left < right <= w and right - left > w * 0.65):
        left, right = 0.05 * w, 0.95 * w
    # A fixed decoration can cover the nominal footer area. Work upwards from the bottom.
    floor = h - max(8, h * 0.02)
    candidates = []
    manual_number = None
    if number:
        for part in effective:
            tree = readxml(deck.data[part["part"]])
            if any(
                sp.find(".//p:ph", NS) is None and sp.find(".//a:fld[@type='slidenum']", NS) is not None
                for sp in tree.findall("p:cSld/p:spTree/p:sp", NS)
            ):
                number = False
        first = int(deck.pres.get("firstSlideNum", "1"))
        for x in extras:
            if number and norm(x.get("text")) == str(first + n - 1) and x["box"][1] > h * 0.72:
                manual_number = x
                number = False
    if number:
        candidates.append(("number", str(first + n - 1), "sldNum", "r"))
    if footer and not any(norm(footer) in t for t in present):
        candidates.append(("footer", footer, "ftr", "ctr"))
    if visible:
        refs = listed(page.get("refs")) or [r for b in blocks for r in listed(b.get("refs"))]
        line = spec.get("source_line")
        if refs and not line:
            material = [ev.lookup(r) for r in refs]
            row = next(
                (x for x in material if ev.scientific(x) and not x["path"].lower().endswith(".pptx")),
                material[0],
            )
            label = row["path"] + "::" + row["locator"]
            line = ("来源　" if re.search(r"[\u3400-\u9fff]", page["title"]) else "Source  ") + label
        needle = re.sub(r"^(?:source|来源|出处)\s*[:：]?\s+", "", norm(line))
        if not line:
            issues.append(f"p{n}: no source locator to show. Supply refs and source_line.")
        elif not any(needle in t for t in present + [norm(b.get("caption", "")) for b in blocks]):
            candidates.append(("source", line, None, "l"))
        elif not spec.get("source_line"):
            spec["source_line"] = needle

    def collides(box):
        x, y, bw, bh = box
        return any(u < x + bw and u + uw > x and v < y + bh and v + vh > y for u, v, uw, vh in obstacles)

    items = []
    for key, text, kind, align in candidates:
        pt = style.get("source_pt" if key == "source" else "footer_pt") or (
            12 if key == "source" else 11
        )
        needed = width(text) * pt + 5
        high = max(18, pt * 1.52)
        slot = None
        box = None
        for s in slots:
            rect = s.get("box_pt")
            if kind and s["type"] == kind and s["idx"] not in occupied and rect:
                x, y, bw, bh = rect
                if (
                    0 <= x
                    and 0 <= y
                    and x + bw <= w + 0.1
                    and y + bh <= h + 0.1
                    and bw >= needed
                    and bh >= pt * 1.25
                    and not collides(rect)
                ):
                    slot, box = s["idx"], rect
                    break
        if not box:
            # Keep a real gap between authored objects and master rules. On compact
            # layouts place the source and slide number in the same free row.
            bottom = floor
            while bottom - high >= h * 0.70:
                across = [
                    (u, u + uw) for u, v, uw, vh in obstacles if v < bottom and v + vh > bottom - high
                ]
                start = left
                gaps = []
                for a, b in sorted(across) + [(right + 5, right + 5)]:
                    if min(right, a - 5) - start >= needed:
                        gaps.append((start, min(right, a - 5)))
                    start = max(start, b + 5)
                if gaps:
                    a, b = max(gaps, key=lambda pair: pair[1] - pair[0]) if key != "number" else gaps[-1]
                    if key == "number":
                        a = max(a, b - max(25, needed))
                    box = [a, bottom - high, b - a, high]
                    break
                bottoms = [v for _, v, _, vh in obstacles if v < bottom and v + vh > bottom - high]
                if not bottoms:
                    break
                bottom = max(bottoms) - 3
        if not box:
            issues.append(f"p{n}: no safe space for {key}. Shorten label or move conflicting blocks.")
            continue
        block = dict(
            name={"source": "Source", "footer": "Footer", "number": "Slide number"}[key],
            text=text,
            align=align,
            font=style.get("font"),
            pt=pt,
            color=style.get("footer_color", "tx1"),
        )
        items.append((key, block, slot, box))
        obstacles.append(box)
    # Protect explicit footer objects, including captions with their own local font override.
    reserve = [box for _, _, _, box in items] + [extra["box"] for extra in extras]
    bottom = min([h] + [box[1] - 3 for box in reserve if box[1] >= h * 0.70])
    return items, manual_number, bottom
