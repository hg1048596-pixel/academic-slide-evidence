"""Synthetic example only. Create inputs locally, build and verify; no prebuilt results."""

from pathlib import Path
from copy import deepcopy
from tempfile import mkdtemp
from hashlib import sha256
import json
import subprocess
import sys
from zipfile import ZipFile
from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]


def put(p, value):
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def run(base, extra=(), expected=0, root=ROOT, output="output"):
    p = subprocess.run(
        [
            sys.executable,
            "-B",
            str(root / "scripts/build.py"),
            "--input",
            str(base / "input"),
            "--work",
            str(base / "work"),
            "--out",
            str(base / output),
            *extra,
        ],
        check=False,
    )
    if p.returncode not in ((0, 2) if expected is None else (expected,)):
        raise RuntimeError(f"Unexpected exit code {p.returncode} (expected {expected}). Inspect {base}")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def compare(base, other, original):
    """Local ablation, never use a formal case. Only run a trusted checkout."""
    assert (other / "scripts/build.py").is_file() and other != ROOT
    casefile = base / "input/case.json"
    jobfile = base / "input/artifacts/slide-workorder.json"
    planfile = base / "work/plan.json"
    orig_case, orig_job = load(casefile), load(jobfile)
    rows = []
    try:
        for condition in ["clean", "swap", "unit", "metadata", "order", "schema", "retention"]:
            plan, case, job = deepcopy(original), deepcopy(orig_case), deepcopy(orig_job)
            p = plan["slides"][0]
            chart = p["blocks"][0]["chart"]
            if condition == "swap":
                chart[1][1], chart[2][1] = chart[2][1], chart[1][1]
            if condition == "unit":
                chart[0][1] = "Residual (V)"
            if condition == "metadata":
                p["refs"].append("artifacts/slide-workorder.json::#/duration_seconds")
                p["notes"] += " The sample contained 60 instruments."
            if condition == "order":
                del job["total_slides"]
                job["constraints"] = {"total_slides": 3}
            if condition == "retention":
                p["blocks"][0]["caption"] = "Instrument minus reference, one reading per condition."
            if condition == "schema":
                case["output_contract"] = {
                    "required": orig_case["output_contract"],
                    "properties": {"content_map": {"type": "object"}},
                }
            put(casefile, case)
            put(jobfile, job)
            put(planfile, plan)
            for tag, root in [("reference", other), ("candidate", ROOT)]:
                out = f"{condition}-{tag}"
                run(base, expected=None, root=root, output=out)
                result = load(base / out / "result.json")
                assert result["export_artifact"] and len(result["previews"]) == 2
                rows.append(
                    dict(
                        test=condition,
                        version=tag,
                        status=result["status"],
                        issues=result["exceptions"],
                        inputs=load(base / out / "version.json")["input_sha256"],
                        plan=load(base / out / "version.json")["plan_sha256"],
                    )
                )
            assert all(rows[-1][k] == rows[-2][k] for k in ["inputs", "plan"])
            print("Compared", condition, rows[-2]["status"], rows[-1]["status"], rows[-1]["issues"])
            if condition == "clean":
                assert rows[-1]["status"] == rows[-2]["status"] == "ok"
            else:
                reason = {
                    "swap": "cell does not match",
                    "unit": "source unit",
                    "metadata": "unbound numbers",
                    "order": "total_slides",
                    "schema": "$.content_map",
                    "retention": "Required original wording",
                }[condition]
                assert rows[-1]["status"] == "partial" and any(reason in i for i in rows[-1]["issues"])
    finally:
        put(casefile, orig_case)
        put(jobfile, orig_job)
        put(planfile, original)
        put(base / "comparison.json", rows)


def main():
    base = Path(mkdtemp(prefix="synthetic-slides-")).resolve()
    print("Synthetic example only", base, flush=True)
    src = base / "input"
    out = base / "output"
    art = src / "artifacts"
    work = base / "work"
    art.mkdir(parents=True)
    work.mkdir()
    contract = [
        "case_id",
        "status",
        "editable_source",
        "export_artifact",
        "content_map",
        "compliance_checks",
        "exceptions",
    ]
    put(src / "case.json", {"case_id": "SYN-DRIFT", "output_contract": contract})
    put(art / "slide-workorder.json", dict(mode="generate", total_slides=2, duration_seconds=60))
    (src / "task.md").write_text(
        "Synthetic demonstration. Present paired readings and limits in two slides.", encoding="utf-8"
    )
    data = {
        "method": "Signed residual = instrument minus reference (mV), one reading per condition.",
        "results": "Table A. At rest: -0.0123 mV. Under load: 0.0600 mV.",
        "limits": "No repeated runs or uncertainty estimate. These readings cannot establish repeatability.",
    }
    put(src / "material.json", data)
    template = art / "target-template.pptx"
    Presentation().save(template)
    method, results, limits = ["material.json::#/" + k for k in data]
    plan = dict(
        mode="generate",
        count=2,
        seconds=60,
        audience="Instrumentation team",
        required=[method, results, limits],
        retain=[dict(id=results, quote="Table A", pages=[1], where="slide")],
        slides=[
            dict(
                title="The residual changes sign under load",
                role="observation",
                seconds=35,
                layout="slideLayout2.xml",
                refs=[method, results],
                blocks=[
                    dict(
                        slot=1,
                        chart=[
                            ["Condition", "Residual (mV)"],
                            ["At rest", "-0.0123"],
                            ["Under load", "0.0600"],
                        ],
                        caption="Table A. Instrument minus reference, one reading per condition.",
                        refs=[results, method],
                        cell_refs={
                            "B2": dict(id=results, quote="At rest: -0.0123 mV"),
                            "B3": dict(id=results, quote="Under load: 0.0600 mV"),
                        },
                        unit_ref=dict(id=method, quote="mV"),
                    )
                ],
                notes="Read the zero line first. The instrument reads below the reference at rest and above it under load.",
            ),
            dict(
                title="Repeatability is still unknown",
                role="limits",
                seconds=25,
                layout="slideLayout2.xml",
                refs=[limits, method],
                body=[
                    "One reading per condition",
                    "No estimate of uncertainty",
                    "Next step: repeat both measurements",
                ],
                notes="A sign change in this pair does not establish the behavior across trials. Repeat the measurement before calibration.",
                uncertainty="No repeated runs.",
            ),
        ],
    )
    put(work / "plan.json", plan)
    run(base)
    result = load(out / "result.json")
    assert set(contract) <= set(result) and result["status"] == "ok"
    assert len(result["previews"]) == 2 and (out / "presentation.pdf").read_bytes().startswith(b"%PDF-")
    deck = Presentation(out / "presentation.pptx")
    assert len(deck.slides) == 2
    assert all(s.has_notes_slide and s.notes_slide.notes_text_frame.text for s in deck.slides)
    chart = next(s.chart for s in deck.slides[0].shapes if s.has_chart)
    assert tuple(chart.series[0].values) == (-0.0123, 0.06)
    with ZipFile(template) as a, ZipFile(out / "presentation.pptx") as b:
        for name in a.namelist():
            if name.startswith(("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/")):
                assert a.read(name) == b.read(name)
    original = sha256((out / "presentation.pptx").read_bytes()).hexdigest()
    if "--test" in sys.argv:
        # Controlled input mutations. Each test changes one dimension.

        for kind in ["count", "time", "precision", "missing-source", "bad-quote", "duplicate-slot"]:
            modified = deepcopy(plan)
            page = modified["slides"][0]
            if kind == "count":
                modified["count"] = 3
            if kind == "time":
                page["seconds"] = 36
            if kind == "precision":
                page["blocks"][0]["chart"][1][1] = "-0.012"
            if kind == "missing-source":
                page["refs"] = ["material.json::#/absent"]
            if kind == "bad-quote":
                page["refs"] = [dict(id=results, quote="not present")]
            if kind == "duplicate-slot":
                page["blocks"].append(dict(slot=1, text="Extra block"))
            put(work / "plan.json", modified)
            if kind in ("missing-source", "bad-quote", "duplicate-slot"):
                run(base, ["--draft"], expected=1)
                err = load(work / "build-error.json")["reason"]
                assert {
                    "missing-source": "Unknown evidence",
                    "bad-quote": "Exact quote missing",
                    "duplicate-slot": "duplicate or missing slot",
                }[kind] in err, err
            else:
                run(base, ["--draft"], expected=2)
                checks = load(out / "checks.json")
                assert not (out / "presentation.pdf").exists()
                if kind == "precision":
                    assert any(u["number"] == "-0.012" for u in checks["unbound_numbers"])
                else:
                    assert any(
                        ("Expected 3 slides" if kind == "count" else "Planned seconds") in s
                        for s in checks["issues"]
                    )
            print("Detected", kind)
        put(work / "plan.json", plan)
        run(base)
        assert sha256((out / "presentation.pptx").read_bytes()).hexdigest() == original
        assert any((work / "history").glob("*/presentation.pdf"))
        print("All six mutations detected. Rebuilt PPTX byte-identical.")
    if "--compare" in sys.argv:
        other = Path(sys.argv[sys.argv.index("--compare") + 1]).resolve()
        compare(base, other, plan)
    print("Synthetic demo only. Review", out, "PPTX SHA-256", original)


if __name__ == "__main__":
    main()
