"""End-to-end smoke test of packaging + validation on a hand-written fixture.

    python -m taskfoundry.validation.smoke --out <dir> [--work <dir>] [--no-mutation]

Loads ``tests_pipeline/fixtures/smoke_draft.json`` (a small, real click
feature: a ``ByteSize`` parameter type with 11 F2P tests), writes the Harbor
package, runs the full ``validate_task`` (lint, offline fast path, harbor nop
and oracle x3, mutation testing) and writes ``evidence/smoke_VALIDATION.md``.
The smoke task is a fixture, not one of the shipped tasks.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from taskfoundry.config import load_profile, project_root
from taskfoundry.models import load_draft
from taskfoundry.packaging import write_task
from taskfoundry.validation import validate_task
from taskfoundry.validation.report import write_report


def main(argv: list[str] | None = None) -> int:
    root = project_root()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--draft", default=str(root / "tests_pipeline" / "fixtures" / "smoke_draft.json"))
    ap.add_argument("--repo", default="click")
    ap.add_argument("--out", required=True, help="directory to write the task package into")
    ap.add_argument("--work", default=None, help="validation work dir (default: <out>/_validation)")
    ap.add_argument("--evidence", default=str(root / "evidence"))
    ap.add_argument("--no-mutation", action="store_true")
    ap.add_argument("--no-harbor", action="store_true")
    args = ap.parse_args(argv)

    profile = load_profile(args.repo, root)
    if "apt_packages" not in profile.extra:
        # click's pager tests need `less`; without it 24 tests fail at base.
        print("note: profile has no apt_packages; using ['less'] for click", file=sys.stderr)
        profile.extra["apt_packages"] = ["less"]

    draft = load_draft(Path(args.draft))
    t0 = time.monotonic()
    task_dir = write_task(draft, profile, Path(args.out))
    print(f"packaged {task_dir}")
    work = Path(args.work) if args.work else Path(args.out) / "_validation"
    result = validate_task(task_dir, profile, work, mutation=not args.no_mutation, harbor=not args.no_harbor)
    json_path, md_path = write_report([result], Path(args.evidence), title="Smoke task validation", stem="smoke_")
    print(f"nop={result.nop_reward} oracle={result.oracle_reward} repeats={result.oracle_repeats} "
          f"mutation={result.mutation_killed}/{result.mutation_total} lint_ok={result.lint_ok}")
    print(f"gates={result.gates}")
    for n in result.notes:
        print("note:", n)
    print(f"passed={result.passed} in {time.monotonic() - t0:.0f}s -> {md_path}")
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
