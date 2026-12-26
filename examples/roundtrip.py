"""Three synthetic calls using the demo input. Never pass competition data to this example."""

from demo import run, put, load, ROOT
from pathlib import Path
import shutil, sys, subprocess
from zipfile import ZipFile


def main():
    cmd = [sys.executable, "-B", str(ROOT / "examples/demo.py")]
    log = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    orig = Path(log.split("Synthetic example only ")[1].splitlines()[0])
    print("Generated", orig)
    src = orig / "input"
    source_plan = load(orig / "work/plan.json")
    for mode in ("edit", "adapt"):
        base = orig / mode
        art = base / "input/artifacts"
        shutil.copytree(src, base / "input")
        (base / "work").mkdir()
        shutil.copyfile(orig / "output/presentation.pptx", art / "starting-deck.pptx")
        job = load(art / "slide-workorder.json")
        job["mode"] = mode
        plan = dict(mode=mode, count=2, seconds=60, audience=source_plan["audience"], slides=[])
        a, b = source_plan["slides"]
        if mode == "edit":
            task = "Keep page one. Clarify page two title only. Keep notes."
            plan["slides"] = [
                dict(
                    role=p["role"],
                    refs=p["refs"],
                    title=p["title"],
                    seconds=p["seconds"],
                    reason="Preserve first result",
                    keep=True,
                    **{"from": i},
                )
                for i, p in enumerate([a, b], 1)
            ]
            p = plan["slides"][1]
            p.pop("keep")
            p.update(
                title="One reading cannot establish repeatability",
                reason="Explain why more trials are needed",
            )
            p["patch"] = {"2": {"find": b["title"], "text": p["title"]}}
        else:
            task = "Explain the results in two slides for trainees. Show a short source line and page numbers."
            plan.update(
                audience="New trainees",
                visible_sources=True,
                page_numbers=True,
                footer_text="Instrument training",
            )
            plan["slides"] = [
                {
                    "from": 1,
                    "role": "reading",
                    "reason": "Define the difference before reading the values",
                    "title": "Which reading is higher?",
                    "seconds": 35,
                    "refs": a["refs"],
                    "body": [
                        "Subtract the reference reading from the instrument reading.",
                        "At rest, the difference is -0.0123 mV.",
                        "Under load, the difference is 0.0600 mV.",
                    ],
                    "notes": "A minus sign means the reference reading is higher. Under load the instrument reads higher. Would we see that again?",
                    "source_line": "Source   Table A",
                },
                {
                    "from": 2,
                    "role": "limitation",
                    "reason": "State the limit and next action",
                    "title": "Repeat the comparison before calibration",
                    "seconds": 25,
                    "refs": b["refs"],
                    "body": ["Only one reading per condition", "Repeatability remains unknown."],
                    "notes": "Measure again under the same conditions. Compare differences across trials to see how stable the readings are.",
                    "source_line": "Source   Limits",
                },
            ]
        job["audience"] = plan["audience"]
        put(art / "slide-workorder.json", job)
        (base / "input/task.md").write_text(task, encoding="utf-8")
        put(base / "work/plan.json", plan)
        run(base)
        if mode == "edit":
            with (
                ZipFile(art / "starting-deck.pptx") as old,
                ZipFile(base / "output/presentation.pptx") as new,
            ):
                for path in ("ppt/slides/slide1.xml", "ppt/notesSlides/notesSlide1.xml"):
                    assert old.read(path) == new.read(path)
        print(mode, base / "output")


if __name__ == "__main__":
    main()
