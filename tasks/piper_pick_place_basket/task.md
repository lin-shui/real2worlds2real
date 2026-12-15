# PiPER pick-and-place task

A dual-arm PiPER station picks one product from the table and places it into a shallow basket.  The task definition,
scene, robot, layout, randomization and hidden evaluation success check come from InSpatio-R2S2R's
`pick_place_basket` task (pinned commit `1ff29e54c933f2ad3694410fbdd7e030be2dc695`, Apache-2.0).

## Task text

> Pick up the object and place it in the basket.

The object is drawn from the public object packages staged into the workcell.  The station serves one SKU per task
configuration because the upstream simulator builds one SKU environment per config.

## Components provided by the branch

- **Robot / scene:** dual PiPER arms (`agilex_piper`), `workcell_sh` scene, shallow basket.
- **Control interface:** joint-space, 20 Hz, 14-D absolute joint targets.  Observations are 14-D joint positions and
  three RGB cameras (`cam_high`, `cam_left_wrist`, `cam_right_wrist`); the branch policy/dataset protocol name is
  `piper_dual_qpos_20hz_h30` (30-step chunks).  See [station_api.md](station_api.md).
- **Hidden judge:** the station reports success only at episode end.  The backend uses the task's evaluation check
  (`eval_success()` in the upstream task config); its code and parameters, along with the scene randomization and layout
  seeds, are fixed by the task definition, not by the candidate.
- **Starts:** sealed start ids map to seeds.  A seed reproduces a layout for the fixed SKU and visual mode; training
  starts draw fresh random seeds.
- **Data:** no InSpatio dataset is copied into this repository.  The task spec points at
  `station:task_data/piper_pick_place_basket` in the station root for the branch's demonstrations (InSpatio
  `piper_dual_qpos_20hz_h30` LeRobot dataset); the conversion/import step is still pending and is not claimed as done.

## Environment and provenance

- Upstream targets Isaac Sim 6.2 / Isaac Lab 3.0.  This repository runs the PiPER task on **Isaac Sim 5.1 / Isaac Lab
  2.3** using the task-local compatibility patch in [`compat/inspatio_5_1.patch`](compat/inspatio_5_1.patch).  The
  patch changes simulation API calls, quaternion boundary conversions, and camera prim preparation; it does not
  change the task's reward, success predicates, geometry, or physics parameters.
- The compatibility spike ran on `spark` (aarch64, NVIDIA GB10): env build, reset, stepping, `eval_success()` call and
  the three-camera render ran under Isaac Sim 5.1.  See
  [docs/inspatio_5_1_compat_spike.md](../../../docs/inspatio_5_1_compat_spike.md).
- The public object packages are anonymous `obj_*` IDs; their mapping to the upstream `Capture_RI_*` products is not
  assumed.  The task-local config `piper_pick_place_public` selects the objects present in the staged workcell
  manifest.
- Real-robot validation is pending.  Simulation success is intermediate evidence only.

## Scope / open items

- One station env and one SKU per station process; the object-OOD and appearance-OOD splits require their own
  staged SKUs/task configs.
- Visual mode is a station option (`--piper-visual-mode clean|random`); the first integration uses `clean`.
- Dynamics, camera pixel parity and positive-case judge parity against upstream 6.2 have not yet been established.
  The 5.1 port is reported as a port, not as the upstream validated environment.
