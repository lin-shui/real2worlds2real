# PiPER pick-and-place station interface

Backend: `station_backend_piper.py:PiperStation` (runtime `isaac`).  The station serves one environment
(`num_envs: 1`) because the upstream InSpatio task builds one SKU environment per task config.

## Observation

All arrays have a leading env axis (N = 1).

| Key | Shape / dtype | Meaning |
|---|---|---|
| `state` | `(N, 14)` float32 | joint positions; order `left.j0..j5, left.gripper, right.j0..j5, right.gripper`; arm joints in rad, gripper opening in m |
| `cam_high` | `(N, 480, 640, 3)` uint8 | head camera RGB |
| `cam_left_wrist` | `(N, 480, 640, 3)` uint8 | left wrist camera RGB |
| `cam_right_wrist` | `(N, 480, 640, 3)` uint8 | right wrist camera RGB |
| `step` | `(N,)` int64 | control steps since this episode started |
| `active` | `(N,)` bool | whether this row's current episode counts |

The camera keys are InSpatio's `cam_high`, `cam_left_wrist` and `cam_right_wrist`; the simulator entities they come from
are `camera_top`, `camera_left_wrist` and `camera_right_wrist`.

## Action

- Shape `(N, 14)` float32, finite.
- 14 absolute joint targets in the same order as `state` (arm joints in rad, gripper opening in m).
- Control rate 20 Hz.  The branch policy recipe is `piper_dual_qpos_20hz_h30` (30-step chunks).  The station's
  transport reports `hold: "measured_joints"`: staying still means sending the measured `state`.
- The action contract is InSpatio's PiPER joint-space contract; no extra action interface is invented.

## `info()` facts

The backend reports:

```json
{
  "task": "...",
  "text": "Pick up the object and place it in the basket.",
  "control_hz": 20.0,
  "max_steps": 1200,
  "labels": {},
  "joint_names": ["left.j0", "...", "right.gripper"],
  "action_dim": 14,
  "interface": "piper_dual_qpos_20hz_h30",
  "hold": "measured_joints",
  "joint_key": "state",
  "proprio": ["state"],
  "image_keys": ["cam_high", "cam_left_wrist", "cam_right_wrist"],
  "success_check_steps": 15,
  "kinematics": false
}
```

`max_steps` is the task's `max_episode_s * control_hz` (60 s * 20 Hz = 1200).  `--piper-max-steps` overrides it only
for smoke tests; it is not the task protocol.

`fk` / `ik` are not offered (`kinematics: false`): this is a joint-space task.

## Starts and judge

- Sealed partition start ids map to seeds; a reset reproduces the task's layout and randomization for the fixed SKU
  and visual mode.  Training resets use fresh random seeds.
- The hidden judge is the task's own evaluation check (`eval_success()`); its code and parameters stay in the fixed
  task backend.  Success is reported only in the `ended` record at episode end.
- The task's success predicate is evaluated every `success_check_steps` control steps (default 15, the pi0.5
  synchronous `execute_horizon` used by InSpatio's closed-loop evaluation, which checks before each chunk).  After it
  first evaluates true, the backend holds the last action for the task's `settle_s` and evaluates the judge once more,
  mirroring InSpatio's evaluation.  Timeouts end as failures.  `--piper-success-check-steps 1` restores a per-step
  check for diagnostics; it is not the default evaluation timing.
- The reset settles the robot at the home pose for the task's `settle_s` before the episode's first control step,
  mirroring InSpatio's evaluation setup.

## Environment arguments

| Argument | Meaning |
|---|---|
| `--piper-inspatio-root` | pinned InSpatio checkout (default: `INSPATIO_ROOT`) |
| `--piper-asset-root` | staged workcell root with `assets/asset_manifest.json` (default: `R2S2R_ASSET_ROOT`) |
| `--piper-task` | registered task name; default `piper_pick_place_public` (public objects from the staged manifest) |
| `--piper-sku` | one SKU from the task config (default: first) |
| `--piper-visual-mode` | `clean` or `random` (default: `clean`) |
| `--piper-max-steps` | test-only step limit override; 0 keeps the task limit |
| `--piper-success-check-steps` | evaluate the success predicate every N control steps (default 15) |

Launch on a host with Isaac Sim 5.1 through the trunk station launcher (it starts the Isaac app before loading the
backend); the station block is in [task.json](task.json).  Set `INSPATIO_ROOT` and `R2S2R_ASSET_ROOT` in the station
host environment (or pass the corresponding `--piper-*` arguments in a site-specific spec).

## Known limits

- One env / one SKU per station process; `num_envs > 1` is refused.
- The public `obj_*` SKUs are used; upstream `Capture_RI_*` assets are not assumed.
- InSpatio's closed-loop policy checks success before each chunk; the backend defaults to the same 15-step cadence
  and performs the same settle/final check.  A policy with a different execution horizon must set
  `--piper-success-check-steps` to that horizon for comparable termination timing.
- The task spec declares the `program` deliverable, but the program path has not yet been exercised by the smoke tests.
- The 5.1 compatibility patch is applied to the InSpatio checkout by the operator; see `compat/README.md`.
- No real-robot station is provided here; real validation remains pending.
- The campaign's sandboxed `evaluate` tool requires a Linux coordinator with working unprivileged `bwrap` (and a
  multiarch-compatible `/lib64`).  It was validated from an x86_64 ai-silk coordinator against the spark station;
  spark itself cannot run the sandbox.
