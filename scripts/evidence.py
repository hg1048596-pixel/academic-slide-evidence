"""Evidence lookup, exact quote checks, numeric triage and input/slide coverage."""

from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path

from package import digest


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write(path, data):
    Path(path).write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


def listed(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


_NUMBER = re.compile(
    r"(?<![\d.])(?:[<>≤≥]=?\s*)?(?:[+\-±][ \t]*)?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?(?:\s*%|‰)?"
)
# Check scale and glyphs only when a recognized unit follows this exact quantity.
# Compound units, typography and transformations still require explicit verification.
_UNIT = re.compile(r"[ \t]*(°[CFK]|[fpnumkMGμ]?(?:V|W|Hz|Pa|mol|J))(?![A-Za-zμ/])")


def tokens(text):
    # Keep precision, sign, exponent, inequality, uncertainty and percentages.
    return _NUMBER.findall(text.replace("−", "-").replace("％", "%"))


def quantities(text):
    canonical = text.translate(str.maketrans({"−": "-", "％": "%", "℃": "°C", "℉": "°F", "µ": "μ"}))
    for token in _NUMBER.finditer(canonical):
        hit = _UNIT.match(canonical, token.end())
        if hit:
            yield token[0], hit[1]


def key(v):
    return "".join(v.split())


# Require both an explicit presentation cue and a matching, cited scheduling field.
# A timing citation can never ground the sample size, even if both use the same digits.
_TIMING = re.compile(
    r"(?:汇报|报告|讲解|演讲|演示|发言|展示)(?:的)?(?:总)?(?:时长|用时|耗时|时间|预算|限定|限时)(?:为|是|共|约|共计)?"
    r"|\b(?:talk|presentation|briefing|speaking)(?:\s+(?:total|time|duration|limit|budget|is|takes|lasts|of|for)){0,5}",
    re.IGNORECASE,
)
_DURATION = re.compile(
    r"\s*[：:=]?\s*(\d+(?:\.\d+)?)\s*(秒|分钟|s(?:ec(?:ond)?s?)?\b|min(?:ute)?s?\b)", re.IGNORECASE
)


def schedule_only(text, refs, ev):
    limits = {}
    for ref in listed(refs):
        row = ev.lookup(ref)
        if Path(row["path"]).name.lower() != "slide-workorder.json" and not (
            row["path"] in ev.metadata and row["path"].endswith(".json")
        ):
            continue
        field = row["locator"].rsplit("/", 1)[-1]
        suffix = re.fullmatch(
            r"(?:talk_|presentation_|total_)?(?:time|duration)_?(seconds?|secs?|minutes?|mins?)",
            field,
            re.IGNORECASE,
        )
        value = row["text"].strip()
        if suffix and re.fullmatch(r"\d+(?:\.\d+)?", value):
            seconds = Decimal(value) * (60 if suffix[1].lower().startswith("m") else 1)
            limits[seconds] = row["id"]
    if not limits:
        return text, []
    spans = []
    for prefix in _TIMING.finditer(text):
        m = _DURATION.match(text, prefix.end())
        if m:
            seconds = Decimal(m[1]) * (60 if m[2] == "分钟" or m[2].lower().startswith("m") else 1)
            if seconds in limits:
                spans.append((m.start(1), m.end(1), m[1], limits[seconds]))
    for a, b, _, _ in reversed(spans):
        text = text[:a] + " " + text[b:]
    return text, spans


class Evidence:
    def __init__(self, source, work, inventory):
        self.source, self.work, self.inventory = source, work, inventory
        self.index = {}
        self.by_id = {}
        self.used = {}
        self.metadata = set()
        with (work / "evidence.jsonl").open(encoding="utf-8") as f:
            for line in f:
                row = json.loads(line)
                self.by_id[row["id"]] = row
                self.index[row["id"]] = row
                self.index[row["path"] + "::" + row["locator"]] = row

    def lookup(self, ref):
        identifier = ref.get("id", ref.get("ref")) if isinstance(ref, dict) else ref
        row = self.index.get(identifier)
        if not row:
            raise ValueError(
                f"Unknown evidence {identifier!r}. Search evidence.jsonl for the exact id or path::locator"
            )
        return row

    def cite(self, refs, n):
        found = []
        for ref in listed(refs):
            row = self.lookup(ref)
            txt = row["text"]
            if isinstance(ref, dict) and "quote" in ref:
                quote = ref["quote"]
                if not quote or quote not in txt:
                    raise ValueError("Exact quote missing in " + row["id"])
                txt = quote
            record = {k: row[k] for k in ["id", "path", "locator"]}
            record["excerpt"] = txt[:450]
            if len(txt) > 450:
                record["truncated"] = True
            record["text_sha256"] = digest(txt.encode())
            record["file_sha256"] = self.inventory["files"][row["path"]]["sha256"]
            if record not in found:
                found.append(record)
            self.used.setdefault(row["id"], set()).add(n)
        return found

    def image(self, ref):
        row = self.lookup(ref)
        path = self.source / row["path"]
        if row.get("kind") == "image":
            raw = (self.work / row["asset"] if row.get("asset") else path).read_bytes()
            if row.get("asset") and digest(raw)[:20] not in row["asset"]:
                raise ValueError("Changed image bytes for " + row["id"])
            return raw
        if row.get("kind") != "pdf" or not isinstance(ref, dict) or "crop" not in ref:
            raise ValueError(
                "Use an indexed image, or {id: PDF page id, crop: [x0,y0,x1,y1]} in PDF points"
            )
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz
        with fitz.open(str(path)) as pdf:
            page = pdf[int(row["locator"][2:]) - 1]
            clip = fitz.Rect(ref["crop"])
            if clip.is_empty or not page.rect.contains(clip) or page.rotation:
                raise ValueError("Invalid or rotated source region, verify crop in PDF viewer")
            return page.get_pixmap(matrix=fitz.Matrix(3, 3), clip=clip, alpha=False).tobytes("png")

    def scientific(self, row):
        """A scheduling number or a template example cannot substantiate a measurement."""
        name = Path(row["path"]).name.lower()
        if row["path"] in self.metadata or name in (
            "slide-workorder.json",
            "task.md",
            "target-template.pptx",
        ):
            return False
        if name == "case.json":
            return bool(
                re.match(
                    r"^#/(?:material|data|source|evidence|results|paper|abstract|full_text|tables|figures)(?:/|$)",
                    row["locator"],
                    re.IGNORECASE,
                )
            )
        return row.get("kind") != "image"

    def check(self, text, refs, derived=None):
        # Local matches are candidates for review, not semantic entailment.
        matches, units = {}, {}
        for ref in listed(refs):
            row = self.lookup(ref)
            if not self.scientific(row):
                continue
            raw = ref.get("quote", row["text"]) if isinstance(ref, dict) else row["text"]
            for tok in tokens(raw):
                matches.setdefault(key(tok), set()).add(row["id"])
            if not row["path"].lower().endswith((".pptx", ".potx")):
                for token, unit in quantities(raw):
                    units.setdefault(key(token), set()).add(unit)
        if derived and any(not isinstance(v, str) or not v.strip() for v in derived.values()):
            raise ValueError("Every derivation requires a nonempty explanation")
        text, timing = schedule_only(text, refs, self)
        checked = {
            tok: {
                "candidates": sorted(matches.get(key(tok), [])),
                "derivation": (derived or {}).get(tok),
            }
            for tok in dict.fromkeys(tokens(text))
        }

        for tok, unit in quantities(text):
            allowed = units.get(key(tok), set())
            if allowed and unit not in allowed:
                checked[tok].update(
                    candidates=[], unit_conflict={"displayed": unit, "cited": sorted(allowed)}
                )
        for _, _, tok, identifier in timing:
            # Preserve any non-time occurrences in the same block (including unbound ones).
            if tok not in checked:
                checked[tok] = {
                    "candidates": [],
                    "derivation": f"presentation duration, {identifier}",
                    "context": "schedule",
                }
            else:
                checked[tok]["also_time_ref"] = identifier
        return checked

    def coverage(self, plan):
        excluded = {}
        for k, reason in plan.get("omit", {}).items():
            if not reason:
                raise ValueError("Missing omission rationale for " + k)
            excluded[self.lookup(k)["id"]] = reason
        required = {self.lookup(k)["id"] for k in plan.get("required", [])}
        for name in listed(plan.get("required_paths")):
            ids = {r["id"] for r in self.by_id.values() if r["path"] == name}
            if not ids:
                raise ValueError("No evidence found in required file " + name)
            required.update(ids)
        for prefix in listed(plan.get("required_prefixes")):
            ids = {
                r["id"]
                for r in self.by_id.values()
                if (r["path"] + "::" + r["locator"]).startswith(prefix)
            }
            if not ids:
                raise ValueError("No evidence under " + prefix)
            required.update(ids)
        if excluded.keys() & self.used.keys():
            raise ValueError(
                "An evidence row is both omitted and cited: "
                + str(sorted(excluded.keys() & self.used.keys()))
            )
        result = []
        for code, rec in self.by_id.items():
            pages = sorted(self.used.get(code, []))
            result.append(
                {
                    "id": code,
                    "path": rec["path"],
                    "locator": rec["locator"],
                    "slides": pages,
                    "required": code in required,
                    "omission": excluded.get(code),
                    "status": "cited" if pages else "excluded" if code in excluded else "unmapped",
                }
            )
        return result


def retention(plan, records, evidence, issues):
    """Check requested verbatim material at actual slide destinations, not just the citation list."""
    report = []
    for item in plan.get("retain", []):
        row = evidence.lookup(item)
        quote = item.get("quote", row["text"])
        if not quote.strip() or quote not in row["text"]:
            raise ValueError("Check verbatim retention quote for " + row["id"])
        where = item.get("where", "slide")
        if where not in ("slide", "notes", "either"):
            raise ValueError("retain.where should be slide, notes or either")
        allowed = listed(item.get("pages"))
        hits = []
        for rec in records:
            n = rec["slide"]
            if (allowed and n not in allowed) or n not in evidence.used.get(row["id"], set()):
                continue
            # Do not count autogenerated timing and source markers as audience content.
            for field, text in (("slide", rec["rendered_text"]), ("notes", rec["notes"])):
                if where in (field, "either") and quote in text:
                    hits.append({"slide": n, "where": field})
        report.append(
            {"id": row["id"], "quote": quote, "where": where, "pages": allowed, "matches": hits}
        )
        if not hits:
            issues.append(
                f"Required original wording absent or uncited: {row['id']} {quote[:72]!r} ({where}, pages {allowed or 'any'})."
            )
    return report
