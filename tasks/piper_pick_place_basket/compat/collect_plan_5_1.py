#!/usr/bin/env python3
"""Run the InSpatio collection `plan` stage under Isaac Sim 5.1.

On Isaac Sim 6.2 the InSpatio `collect plan` CLI imports the task configuration, which imports
`isaaclab.envs` and `pxr`; on the shared 5.1 environment `pxr` is only available after the Isaac
Sim app has started.  This wrapper starts the app first and then calls the same planner on the
pinned InSpatio checkout.  The physics, render and finalize stages use the normal InSpatio CLI;
physics/render start the app themselves.  See the task README for the full commands.

Example:
    isaaclab.sh -p tasks/piper_pick_place_basket/compat/collect_plan_5_1.py --headless \
        --inspatio-root "$INSPATIO_ROOT" --asset-root "$R2S2R_ASSET_ROOT" \
        --run /path/to/run --task pick_place_basket_workspace --count 1 --seed 0 \
        --only visual_mode=clean
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from isaaclab.app import AppLauncher

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
AppLauncher.add_app_launcher_args(ap)
ap.add_argument("--inspatio-root", default=os.environ.get("INSPATIO_ROOT", ""),
                help="pinned InSpatio-R2S2R checkout (default: INSPATIO_ROOT)")
ap.add_argument("--asset-root", default=os.environ.get("R2S2R_ASSET_ROOT", ""),
                help="staged workcell asset root (default: R2S2R_ASSET_ROOT)")
ap.add_argument("--run", required=True, help="new collection run directory")
ap.add_argument("--task", required=True, help="registered InSpatio task name")
ap.add_argument("--count", type=int, required=True)
ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--only", nargs="*", default=[], metavar="KEY=V1,V2")
a = ap.parse_args()

if a.inspatio_root:
    sys.path.insert(0, str(Path(a.inspatio_root).expanduser() / "src"))
if a.asset_root:
    os.environ["R2S2R_ASSET_ROOT"] = str(Path(a.asset_root).expanduser())
if not a.inspatio_root:
    raise SystemExit("pass --inspatio-root or set INSPATIO_ROOT")
if not a.asset_root:
    raise SystemExit("pass --asset-root or set R2S2R_ASSET_ROOT")

app = AppLauncher(a).app
rc = 0
try:
    from r2s2r.collect.pipeline.plan import plan
    from r2s2r.tasks.registry import get_task

    plan(Path(a.run).expanduser(), get_task(a.task), a.count, a.seed, a.only)
    print("PLAN_OK", flush=True)
except Exception:  # noqa: BLE001 - print before the app is torn down
    import traceback
    traceback.print_exc()
    rc = 1
finally:
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(rc)
