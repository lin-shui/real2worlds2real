#!/usr/bin/env python3
"""Apply the task-local Isaac Sim 5.1 compatibility patch to a pinned InSpatio-R2S2R checkout.

The upstream PiPER task targets Isaac Sim 6.2 / Isaac Lab 3.0.  The trunk shares Isaac Sim 5.1 / Isaac Lab 2.3, so the
patch under this directory adapts the task's simulation API and quaternion conventions.  The checkout is never
modified in place by the repository; this script applies the patch to the operator's copy.

    python apply_inspatio_5_1.py --inspatio-root /path/to/InSpatio-R2S2R
    python apply_inspatio_5_1.py --inspatio-root /path/to/InSpatio-R2S2R --check

The patch is idempotent: a checkout that already has it applied is reported as such.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

EXPECTED_COMMIT = "1ff29e54c933f2ad3694410fbdd7e030be2dc695"
PATCH = Path(__file__).with_name("inspatio_5_1.patch")


def patched_names() -> list[str]:
    names = []
    for line in PATCH.read_text().splitlines():
        if line.startswith("--- a/"):
            names.append(line[len("--- a/"):])
    return sorted(set(names))


def run(*argv: str, cwd: Path) -> int:
    print("+", " ".join(argv), flush=True)
    return subprocess.run(argv, cwd=cwd).returncode


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--inspatio-root", required=True, help="InSpatio-R2S2R checkout")
    ap.add_argument("--check", action="store_true", help="only check whether the patch can be applied")
    ap.add_argument("--allow-commit-mismatch", action="store_true", help="do not enforce the pinned commit")
    a = ap.parse_args()
    root = Path(a.inspatio_root).expanduser().resolve()
    if not (root / "src" / "r2s2r").is_dir():
        raise SystemExit(f"not an InSpatio-R2S2R checkout (no src/r2s2r): {root}")
    if not PATCH.is_file():
        raise SystemExit(f"patch missing: {PATCH}")
    if (root / ".git").exists():
        commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True)
        if commit.returncode == 0:
            head = commit.stdout.strip()
            if head != EXPECTED_COMMIT and not a.allow_commit_mismatch:
                raise SystemExit(f"checkout HEAD {head} differs from the compatibility patch's commit {EXPECTED_COMMIT}; "
                                 "check out the pinned commit or pass --allow-commit-mismatch")
        else:
            print("warning: cannot read the git HEAD; continuing with the file checks", flush=True)
    else:
        print("notice: no .git directory; file checks are used instead of commit verification", flush=True)
    for rel in patched_names():
        if not (root / rel).is_file():
            raise SystemExit(f"checkout is missing {rel}")

    # Already applied?  A reverse dry-run succeeds only if every hunk is already present.
    if subprocess.run(["patch", "-p1", "--batch", "--forward", "--reverse", "--dry-run", "-i", str(PATCH)],
                      cwd=root, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        print("the Isaac Sim 5.1 compatibility patch is already applied")
        return 0
    # Can it be applied?
    if subprocess.run(["patch", "-p1", "--batch", "--forward", "--dry-run", "-i", str(PATCH)],
                      cwd=root, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode != 0:
        raise SystemExit("the patch does not apply cleanly; the checkout may be a different revision or partially patched")
    if a.check:
        print("patch check OK: it applies cleanly")
        return 0
    code = run("patch", "-p1", "--batch", "--forward", "-i", str(PATCH), cwd=root)
    if code != 0:
        raise SystemExit(f"patch failed with exit code {code}")
    print(f"applied {PATCH} to {root}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
