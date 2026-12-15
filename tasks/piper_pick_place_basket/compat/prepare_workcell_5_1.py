#!/usr/bin/env python3
"""Prepare a derived PiPER workcell for Isaac Sim 5.1's Camera sensor.

The upstream robot.usdc stores its camera prims with a non-canonical `xformOp:transform:cameraRig`.  Isaac Lab 2.3's
Camera sensor builds an XformPrimView over the existing camera prim and requires canonical `[translate, orient, scale]`
operations, so the derived workcell copy must have its camera prims standardized.  This script never edits the upstream
checkout: it edits the staged workcell copy named by --asset-root and updates that copy's asset manifest hash.

Run in the same Isaac Sim 5.1 environment as the station, e.g.:

    isaaclab.sh -p tasks/piper_pick_place_basket/compat/prepare_workcell_5_1.py \
        --headless --asset-root /path/to/staged-workcell

The upstream workcell and the robot asset are unchanged.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

from isaaclab.app import AppLauncher

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
AppLauncher.add_app_launcher_args(ap)
ap.add_argument("--asset-root", required=True, help="staged workcell root holding assets/asset_manifest.json")
ap.add_argument("--robot-usd", default="assets/robots/piper_dual/robot.usdc")
a = ap.parse_args()
app = AppLauncher(a).app

try:
    from pxr import Usd, UsdGeom
    from isaaclab.sim.utils.transforms import standardize_xform_ops

    root = Path(a.asset_root).expanduser().resolve()
    usd = root / a.robot_usd
    manifest_path = root / "assets" / "asset_manifest.json"
    if not usd.is_file():
        raise SystemExit(f"derived robot USD not found: {usd}")
    if not manifest_path.is_file():
        raise SystemExit(f"workcell manifest not found: {manifest_path}")
    stage = Usd.Stage.Open(str(usd))
    changed = skipped = 0
    for prim in stage.Traverse():
        if not prim.IsA(UsdGeom.Camera):
            continue
        order = [op.GetOpName() for op in UsdGeom.Xformable(prim).GetOrderedXformOps()]
        if order == ["xformOp:translate", "xformOp:orient", "xformOp:scale"]:
            skipped += 1
            continue
        if not standardize_xform_ops(prim):
            raise SystemExit(f"could not standardize camera prim {prim.GetPath()}")
        changed += 1
        print(f"standardized {prim.GetPath()}", flush=True)
    if changed:
        stage.GetRootLayer().Save()
        digest = hashlib.sha256(usd.read_bytes()).hexdigest()
        manifest = json.loads(manifest_path.read_text())
        rel = usd.relative_to(root).as_posix()
        found = False
        for entry in manifest.get("files", []):
            if entry.get("path") == rel:
                entry["sha256"] = digest
                found = True
        if not found:
            raise SystemExit(f"manifest has no files entry for {rel}; refusing to leave a stale hash")
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        print(f"updated {manifest_path} hash for {rel}: {digest}", flush=True)
    else:
        print(f"all {skipped} camera prims already use canonical transform ops", flush=True)
finally:
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)
