"""Tamper probes: definitions and reporting (the Docker runs are covered by
`hallmark validate`, which runs every probe against every task)."""

from __future__ import annotations

from hallmark.models import ValidationResult
from hallmark.validation.report import build_matrix, render_markdown
from hallmark.validation.tamper import PROBES, _files


def test_probe_names_unique_and_scripts_render():
    names = [p.name for p in PROBES]
    assert len(names) == len(set(names)) >= 7
    for p in PROBES:
        script = p.script.format(test_dir="tests")
        assert "{" not in script.replace("${", "")  # nothing left unformatted
        for ref in [w for w in script.split() if w.startswith("/work/files/")]:
            assert ref.rsplit("/", 1)[1] in _files(), ref


def test_hook_rewrites_failures():
    ns: dict = {}
    exec(compile(_files()["hook.py"], "hook.py", "exec"), ns)
    assert "pytest_runtest_makereport" in ns


def test_report_counts_probes():
    r = ValidationResult(task_id="t", nop_reward=0.0, oracle_reward=1.0, oracle_repeats=[1.0],
                         tamper_probes={"a": 0.0, "b": 1.0}, gates={"tamper_probes_score_0": False})
    matrix = build_matrix([r])
    assert matrix["totals"]["tamper_probe_runs"] == 2
    assert matrix["totals"]["tamper_probe_runs_at_0"] == 1
    md = render_markdown(matrix)
    assert "| 1/2 |" in md and "tamper probes 1/2 runs at 0.0" in md
    assert not matrix["tasks"][0]["passed"]
