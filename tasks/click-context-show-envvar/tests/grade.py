#!/usr/bin/env python3
"""Reward computation for TaskFoundry task packages (SWE-bench style).

This file is the single source of truth for grading. ``packaging.write_task``
copies it verbatim into every task as ``tests/grade.py``, and the local fast
path (``validation.local``) imports it, so the Harbor verifier and the
generate-fix loop can never disagree about a reward.

It must stay standard-library only and runnable on any Python >= 3.8, because
it executes inside the task image.

Reward rule (organiser spec, exact):

* if any pass-to-pass (P2P / regression) test did not pass  -> 0.0
* else if every fail-to-pass (F2P / feature) test passed     -> 1.0
* else                                                       -> passed F2P / total F2P

"Did not pass" covers failed, errored, skipped/xfailed, and *missing*
(a listed test that did not run at all, e.g. because the agent deleted it or
broke collection). A listed test only counts when it ran and passed.

If the junit report is missing or unparseable (pytest could not even start,
typically because the change under test broke ``import click`` or a conftest,
or the run hit the time limit), the reward is 0.0 and ``grading.json`` records
``status: "no_junit"``. Harbor's "null reward" is reserved for genuine
infrastructure crashes, i.e. this script itself failing to write a reward.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import xml.etree.ElementTree as ET

PASSED = "passed"
FAILED = "failed"
ERROR = "error"
SKIPPED = "skipped"
MISSING = "missing"

# Worst outcome wins when a node id appears more than once in a report
# (e.g. a call that passed plus a teardown error).
_SEVERITY = {PASSED: 0, SKIPPED: 1, FAILED: 2, ERROR: 3}


def _node_id(case: ET.Element, repo_root: str | None) -> str:
    """Rebuild a pytest node id from a junit <testcase>.

    With ``junit_family=xunit1`` pytest records the ``file`` attribute, which
    makes the mapping exact. Without it, the dotted ``classname`` is split
    into a module path plus optional class names by probing the filesystem
    under ``repo_root``; failing that, every dot is treated as a path
    separator.
    """
    name = case.get("name", "")
    classname = case.get("classname", "") or ""
    file_attr = case.get("file")
    parts = classname.split(".") if classname else []
    if file_attr:
        file_attr = file_attr.replace("\\", "/")
        module_parts = file_attr[:-3].split("/") if file_attr.endswith(".py") else []
        if module_parts and parts[: len(module_parts)] == module_parts:
            rest = parts[len(module_parts):]
        else:
            # Module path does not line up with the classname; best effort:
            # anything that starts with an upper-case letter is a class.
            rest = [p for p in parts if p[:1].isupper()]
        return "::".join([file_attr, *rest, name])
    if repo_root:
        for split in range(len(parts), 0, -1):
            candidate = "/".join(parts[:split]) + ".py"
            if os.path.isfile(os.path.join(repo_root, candidate)):
                return "::".join([candidate, *parts[split:], name])
    if parts:
        return "::".join(["/".join(parts) + ".py", name])
    return name


def _case_outcome(case: ET.Element) -> str:
    tags = {child.tag for child in case}
    if "error" in tags:
        return ERROR
    if "failure" in tags:
        return FAILED
    if "skipped" in tags:
        return SKIPPED
    return PASSED


def parse_junit(path: str, repo_root: str | None = None) -> dict[str, str]:
    """Return ``{node_id: outcome}`` from a pytest junit xml file.

    Raises ``FileNotFoundError`` / ``ET.ParseError`` on a missing or broken file.
    """
    tree = ET.parse(path)
    outcomes: dict[str, str] = {}
    for case in tree.iter("testcase"):
        node = _node_id(case, repo_root)
        outcome = _case_outcome(case)
        previous = outcomes.get(node)
        if previous is None or _SEVERITY[outcome] > _SEVERITY[previous]:
            outcomes[node] = outcome
    return outcomes


def compute_reward(
    outcomes: dict[str, str] | None,
    fail_to_pass: list[str],
    pass_to_pass: list[str],
) -> tuple[float, dict]:
    """Apply the reward rule. Returns ``(reward, report)``.

    ``outcomes`` is ``None`` when no junit report could be read.
    """
    if not fail_to_pass:
        raise ValueError("fail_to_pass must not be empty")

    if outcomes is None:
        return 0.0, {
            "status": "no_junit",
            "reward": 0.0,
            "reason": "test report missing or unparseable (pytest did not finish)",
            "f2p": {t: MISSING for t in fail_to_pass},
            "p2p_failed": {},
            "p2p_total": len(pass_to_pass),
        }

    f2p = {t: outcomes.get(t, MISSING) for t in fail_to_pass}
    p2p_failed = {
        t: outcomes.get(t, MISSING)
        for t in pass_to_pass
        if outcomes.get(t, MISSING) != PASSED
    }
    f2p_passed = sum(1 for o in f2p.values() if o == PASSED)

    if p2p_failed:
        reward = 0.0
        status = "regression"
    elif f2p_passed == len(fail_to_pass):
        reward = 1.0
        status = "resolved"
    else:
        reward = f2p_passed / len(fail_to_pass)
        status = "partial" if f2p_passed else "unresolved"

    report = {
        "status": status,
        "reward": reward,
        "f2p_passed": f2p_passed,
        "f2p_total": len(fail_to_pass),
        "p2p_passed": len(pass_to_pass) - len(p2p_failed),
        "p2p_total": len(pass_to_pass),
        "f2p": f2p,
        "p2p_failed": p2p_failed,
        "tests_in_report": len(outcomes),
    }
    return reward, report


def format_reward(reward: float) -> str:
    # Plain decimal, never scientific notation; Harbor parses with float().
    text = f"{reward:.6f}".rstrip("0")
    return text + "0" if text.endswith(".") else text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--junit", required=True)
    ap.add_argument("--f2p", required=True, help="fail_to_pass.json")
    ap.add_argument("--p2p", required=True, help="pass_to_pass.json")
    ap.add_argument("--reward", required=True, help="where to write reward.txt")
    ap.add_argument("--report", required=True, help="where to write grading.json")
    ap.add_argument("--repo-root", default=None)
    args = ap.parse_args(argv)

    with open(args.f2p, encoding="utf-8") as fh:
        fail_to_pass = json.load(fh)
    with open(args.p2p, encoding="utf-8") as fh:
        pass_to_pass = json.load(fh)

    try:
        outcomes: dict[str, str] | None = parse_junit(args.junit, args.repo_root)
    except (OSError, ET.ParseError) as exc:
        print(f"grade.py: cannot read junit report: {exc}", file=sys.stderr)
        outcomes = None

    reward, report = compute_reward(outcomes, fail_to_pass, pass_to_pass)

    os.makedirs(os.path.dirname(os.path.abspath(args.report)), exist_ok=True)
    with open(args.report, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2, sort_keys=True)
    with open(args.reward, "w", encoding="utf-8") as fh:
        fh.write(format_reward(reward) + "\n")

    print(
        f"grade.py: status={report['status']} reward={format_reward(reward)} "
        f"f2p={report.get('f2p_passed', 0)}/{len(fail_to_pass)} "
        f"p2p_failed={len(report['p2p_failed'])}/{len(pass_to_pass)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
