"""Conservative bilingual claim triage. Only people or an agent reading the study can judge support."""

import re
from collections import defaultdict

from evidence import listed

# A boundary must come from a source or an explicit author declaration, never from an old slide.
HORIZON = {
    "annual": r"全年|年度|每年|年均|按年|\b(?:annually|annual(?:ized)?|yearly|year[ -]round|full[ -]year)\b",
    "long term": r"长期|远期|\blong[ -]term\b",
    "lifetime": r"终生|终身|全寿命|全生命周期|\blifetime\b",
    "population": r"所有人群|全部人群|所有人|全国|全球|\b(?:everyone|global(?:ly)?|worldwide|all populations)\b",
}
LIMIT = re.compile(
    r"未(?:曾|实际|直接|进行|能|充分)?(?:测|记录|评价|评估|观察|收集|报告|检验|验证|比较|证实|研究|涉及|覆盖)|"
    r"没有(?:报告|测量|检测|收集|评估|记录)|不(?:可|能|应)(?:据此)?(?:推|外|估|证明|说明|断言|判定|认定)|"
    r"无法(?:据此)?(?:推|估|判断|证明|确定)|"
    r"\b(?:(?:not|never) (?:directly )?(?:measur|evaluat|assess|collect|record|report|test|examin|observ|consid|stud|estimat)|"
    r"(?:cannot|can't|unable to|insufficient to|does not) (?:infer|assume|extrapolate|establish|predict|show|prove|determine|support))",
    re.IGNORECASE,
)
TENTATIVE = re.compile(
    r"是否|能否|可能|尚|待|未|无法|局限|不足|缺少|暂不|不(?:能|可|应|宜|足|清楚|确定|代表|意味|等同)|"
    r"并非|还需|须|需(?:要|补|测|估|监测|进一)|建议|计划|拟|下一步|进一步|没有(?:测|观察|报告|评估|收集|证据)|"
    r"\b(?:may|might|would|could|whether|unclear|unknown|uncertain|needs?|requires?|cannot|can't|insufficient|lack|"
    r"hypothes\w+|should|future|propos\w+|not (?:yet |directly )?(?:measur\w*|assess\w*|observ\w*|evaluat\w*|report\w*|known|establish\w*)|no evidence|do(?:es)? not|did not|not imply|insufficient evidence)\b",
    re.IGNORECASE,
)
DEFINITE = re.compile(
    r"证实|证明|肯定|必然|均可|确(?:实|定)|达到|实现|增加|增幅|上升|改善|节约|节省|提高|提升|下降|降低|减少|有效|获益|"
    r"\b(?:proves?|proven|proved|confirms?|demonstrates?|shows?|will|guarantees?|increases?|decreases?|saves?|reduces?|improves?|leads to)\b",
    re.IGNORECASE,
)
NULL = re.compile(
    r"无(?:效|差别|差异|作用|改善|影响|显著性)|没有(?:效果|差异|作用|影响|改善)|不显著|不起作用|"
    r"\b(?:no (?:significant )?(?:effect|impact|change|difference|improvement)|ineffective|not significant)\b",
    re.IGNORECASE,
)
CORRELATION = re.compile(
    r"相关性?研究|观察性|仅(?:有|为)?相关|不能推断因果|\b(?:observational|correlational|association only|not causal)\b",
    re.IGNORECASE,
)
CAUSAL = re.compile(
    r"导致|引起|造成|决定了|\b(?:causes?|caused|leads? to|resulted in)\b", re.IGNORECASE
)


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[。！？!?；;\n])|(?<=\.)\s+", text) if s.strip()]


def limits(evidence):
    # Index by restriction, never merge unrelated lines into a synthetic quotation.
    index = defaultdict(list)
    for row in evidence.by_id.values():
        if not evidence.scientific(row) or row["path"].lower().endswith((".pptx", ".potx")):
            continue
        for line in sentences(row["text"]):
            for clause in re.split(r"[,，]", line):
                if CORRELATION.search(clause):
                    index["association"].append((row["id"], clause[:260]))
                if not LIMIT.search(clause):
                    continue
                index["absent"].append((row["id"], clause[:260]))
                for name, pattern in HORIZON.items():
                    if re.search(pattern, clause, re.IGNORECASE):
                        index[name].append((row["id"], clause[:260]))
    return index


def terms(text):
    # Only used to request review. Shared terminology does not establish entailment.
    text = re.sub(
        r"测量|观察|报告|研究|显著|结果|影响|效果|差异|比较|证据|评估|\b(?:measure\w*|study|change|effect|impact|difference|significant|with|were|that|this|not|from|there|result\w*)\b",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    return set(re.findall(r"(?=([\u4e00-\u9fff]{2}|\b[A-Za-z]{4,}\b))", text.casefold()))


def audit_claims(plan, records, evidence, issues, warnings):
    index = limits(evidence)
    for page, rec in zip(plan["slides"], records):
        audit_page(page, rec, index, issues, warnings)


def audit_page(page, rec, index, issues, warnings):
    n = rec["slide"]
    scope = page.get("scope") or {}
    if not isinstance(scope, dict):
        raise TypeError(f"p{n}: scope should map study dimensions to short descriptions")
    missing = [
        f
        for f in ("population", "window", "comparison", "endpoint", "strength", "unmeasured")
        if not scope.get(f)
    ]
    available = {src["id"] for src in rec["sources"]}
    flags = rec["claim_review"] = {
        "scope": scope,
        "unrecorded": missing,
        "alerts": [],
        "status": "manual review",
    }
    seen = set()

    def flag(label, where, sentence, identifier, source, blocking=True):
        if (sentence, label) in seen:
            return
        seen.add((sentence, label))
        flags["alerts"].append(
            {
                "rule": label,
                "location": where,
                "claim": sentence[:230],
                "basis": identifier,
                "boundary": source,
                "requires_resolution": blocking,
            }
        )
        target = issues if blocking else warnings
        target.append(
            f"p{n} {where}: review {label} against {identifier}: {source[:110]}. Claim: {sentence[:110]}"
        )
        if blocking:
            flags["status"] = "unresolved"

    parts = [("title", rec["title"]), ("claim", rec.get("claim") or ""), ("notes", rec["notes"])]
    parts += [
        (obj["name"], obj.get("text", ""))
        for obj in rec["objects"]
        if obj.get("kind") not in ("table", "chart")
    ]
    for where, text in parts:
        for sentence in sentences(text):
            if "?" in sentence or "？" in sentence or TENTATIVE.search(sentence):
                continue
            absolute = bool(DEFINITE.search(sentence) or NULL.search(sentence))
            for name, pattern in HORIZON.items():
                if not index[name] or not re.search(pattern, sentence, re.IGNORECASE):
                    continue
                ref, boundary = max(index[name], key=lambda x: x[0] in available)
                flag(
                    f"{name} extrapolation",
                    where,
                    sentence,
                    ref,
                    boundary,
                    absolute and ref in available,
                )
            if CAUSAL.search(sentence):
                for ref, boundary in index["association"]:
                    if ref in available:
                        flag("causal attribution", where, sentence, ref, boundary)
                        break
            if not absolute:
                continue
            for term in listed(scope.get("unmeasured")):
                if (
                    isinstance(term, str)
                    and term.strip()
                    and term.strip().casefold() in sentence.casefold()
                ):
                    flag("unmeasured endpoint", where, sentence, "plan.scope.unmeasured", term)
            if NULL.search(sentence):
                for ref, boundary in index["absent"]:
                    if ref in available and terms(boundary) & terms(sentence):
                        flag(
                            "absence of measurement vs absence of effect",
                            where,
                            sentence,
                            ref,
                            boundary,
                        )
                        break
