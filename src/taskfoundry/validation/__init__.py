"""Validation of TaskFoundry task packages.

* ``validate_task(task_dir, profile, work_dir, *, mutation=True) -> ValidationResult``
* ``validation.local``   - offline Docker fast path (``run_in_docker`` etc.)
* ``validation.grading`` - reward math, shipped inside every task as tests/grade.py
* ``validation.mutation``- mutant generation for the reference patch
* ``validation.report``  - evidence/validation_matrix.json + evidence/VALIDATION.md
"""

from taskfoundry.validation.core import validate_task

__all__ = ["validate_task"]
