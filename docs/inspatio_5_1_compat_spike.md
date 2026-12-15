# InSpatio PiPER task on Isaac Sim 5.1: compatibility spike

First compatibility spike for running the InSpatio-R2S2R `pick_place_basket` task on the shared Isaac Sim 5.1 /
Isaac Lab 2.3 stack.  The task code upstream targets Isaac Sim 6.2 / Isaac Lab 3.0, so the spike adapted a temporary
copy of the pinned InSpatio checkout only.  No upstream change is proposed.

## Environment

- Host: `spark` (SSH alias), aarch64 Linux, NVIDIA GB10.
- Conda env: `robodojo`, Python 3.11.18, `isaacsim` 5.1.0.0, `isaaclab` package 0.54.3 (extension
  `isaaclab.python-2.3.2`), torch 2.9.0+cu130.  Launch: `source ~/robodojo/env.sh`, `conda activate robodojo`,
  `TERM=xterm`, then `~/robodojo/src/third_party/IsaacLab/isaaclab.sh -p <script> --headless`
  (add `--enable_cameras` for image observations).
- InSpatio checkout: `~/InSpatio-R2S2R` (commit `1ff29e54c933f2ad3694410fbdd7e030be2dc695`).
- Assets: workcell files from the pinned GitHub commit; public object packages `obj_000001`..`obj_000006` from
  ModelScope (`r2s2r assets fetch --source ms --ids ...`), because Hugging Face was unreachable on the host.
  Staged into `~/r2s2r-data/V1.0/train6-workcell` with `tools/collect/stage_paper_objects.py` (in a separate venv
  with `usd-core`, so `pxr` was available for the staging tool).

## Spike results

- Physics-stage env (`build_env(SpikeCfg, variant, stage="physics", cameras=False)`): built in ~1.1 s; `reset_episode`
  OK; five zero-action `env.step` calls OK; `env.cfg.eval_success().func(env, ...)` callable (returned `False` on the
  idle state); `observation_manager.compute()` returned the `policy` group with `qpos`/`qvel`.
- Render-stage env with cameras (`--enable_cameras`, `stage="render", cameras=True`): built in ~2.9 s; scene sensors
  `camera_top`, `camera_left_wrist`, `camera_right_wrist`; each camera `data.output["rgb"]` had shape
  `(1, 480, 640, 3)` and dtype `torch.uint8`; reset and step OK.
- **Positive judge case:** after the API/quaternion fixes, the object was placed on the basket floor and held for 0.5 s;
  the task's evaluation check (`eval_success()`) returned `success=True` with `com_inside_cavity=True`,
  `lowest_point_ok=True` and `fingers_free=True`.  This exercises the judge's positive path, not a policy success.
  The first attempt exposed an incorrect WXYZ→XYZW read mapping in the draft patch; it was corrected to
  `[x,y,z,w] = wxyz[[4,5,6,3]]` and the check was re-run.
- The spike used a local task subclass with the public object IDs as `skus` because the task's original
  `Capture_RI_*` asset set is not in the source archive.
- **Expert rollout:** with the pinocchio 2.7 frame fallback, InSpatio's pick-and-place expert completed sealed dev
  seed `382493107` in 188 rows (strict task success true, 16.6 s).
- **Scripted station rollout:** that 188-action trajectory was replayed by a candidate policy through the installed
  site's `station_up.sh` and `eval_runner.py` on sealed dev start 51.  The station reported `success=true` at step 135
  (term `success`, 39.7 s).  For the overlapping 135 steps the replayed actions matched the expert actions within
  5e-6 and the 14-D states within 1.6e-4.

## Compatibility differences and adaptations

The focused patch is
[inspatio_5_1.patch](../tasks/piper_pick_place_basket/compat/inspatio_5_1.patch).  The temporary spike applied it to
`~/InSpatio-R2S2R`; the task-local port now carries these adaptations under
`tasks/piper_pick_place_basket/compat/`.

| Area | InSpatio code (Lab 3.0 / Isaac 6.2) | Isaac 5.1 / Lab 2.3 finding | Adaptation |
|---|---|---|---|
| CoM randomization | `class TargetCenterOfMass(randomize_rigid_body_com)` subclasses a class | `randomize_rigid_body_com` is a plain function; `RigidObject.get_coms()` is `(N, 7)` | reimplement as a `ManagerTermBase` term targeting the 2-D rigid-object layout |
| Actuator config | `ImplicitActuatorCfg(joint_velocity_limit=...)` | field is `velocity_limit_sim` | rename the field |
| Data tensors | `.torch` attribute on sensor/asset data tensors | Lab 2.3 returns `torch.Tensor` directly | drop `.torch` |
| Physics backend check | `env.sim.physics_manager.__name__` | `SimulationContext` has no `physics_manager` | remove the check (the Spark environment is PhysX) |
| PhysX view | `.root_view` | property is `root_physx_view` | rename |
| Warp conversion | `wp.to_torch(...)` / `wp.from_torch(...)` | view methods return `torch.Tensor`; warp 1.8.2 + torch 2.9 fails on `device.is_cpu` | remove warp conversions |
| Index methods | `write_*_to_sim_index`, `set_joint_position_target_index` | Lab 2.3 methods have no `_index` suffix | strip `_index` |
| Quaternion convention | XYZW (`Rotation.as_quat()`) in initial states, layout/placement writes and pose reads | Lab 2.3 uses WXYZ for `InitialStateCfg.rot`, `write_root_*_to_sim` and the `*_pose_w` tensors | convert at the simulation boundary (initial states, writes, pose reads); keep internal math XYZW |
| Camera prims | camera sensor over an existing camera prim | Lab 2.3 `Camera` builds `XformPrimView` and requires canonical `[translate, orient, scale]` ops; InSpatio's robot camera prims use `xformOp:transform:cameraRig` | call `standardize_xform_ops` on the camera prims in the **derived** workcell `robot.usdc` and update its manifest hash; upstream asset untouched |
| Expert kinematics | `Frame.parentJoint` | pinocchio 2.7.0 exposes `Frame.parent` | use a fallback in `collect/experts/planning/kinematics.py`; needed for the InSpatio expert, not for station policy actions |

The quaternion-convention difference is semantic, not just an API rename: it must be covered by parity checks
(observations, object poses, success decisions), not only by an import/step smoke test.

## Station integration smoke

The first task-local backend (`tasks/piper_pick_place_basket/station_backend_piper.py`) was exercised through the
trunk station server/client on the same host.  The smoke used `--piper-max-steps 5` so it would finish quickly:

- `info()` returned `interface=piper_dual_qpos_20hz_h30`, `action_dim=14`, `hold=measured_joints`, `joint_key=state`,
  image keys `[cam_high, cam_left_wrist, cam_right_wrist]`, and the task text.
- A sealed `reset_partition` start (seed) reset via the InSpatio render stage; reset + hold gave a 5-step timeout
  (`all_done=true`, `active=false`).
- Observations had `state` `(1,14)` float32 and the three camera keys `(1,480,640,3)` uint8; the training reset
  exercised the automatic `after_train_episodes` reset (the observation returned with `step=0`).
- `eval_runner.py` with a hold policy produced the expected timeout record and wrote the program-style artifacts
  (outcome, steps trace, keyframes).

The positive judge case was reached in a standalone env test; a policy rollout reaching success through the station
has not been run yet.

## Not yet validated

- Equality of the hidden judge and trajectories with InSpatio's **6.2 reference** on fixed seeds/layouts; the
  comparisons above are within the 5.1 port (expert rollout vs station replay).
- Dynamics, camera intrinsics/pixels and Rich DR appearance parity with the upstream 6.2 environment.
- The full collection pipeline and the closed-loop policy evaluation (`r2s2r eval`) beyond the expert replay above;
  the expert itself now runs on 5.1.
- Station backend mapping to the branch policy contract: `state` (14-D qpos), `cam_high`, `cam_left_wrist`,
  `cam_right_wrist`, task text; `action_dim: 14`, `hold: measured_joints`, `control_hz: 20`.
- Python 3.11 vs the documented 3.12 and torch 2.9 vs the upstream reference environment should be recorded as
  environment differences for any parity/caveat statement.
- The trunk campaign's sandboxed `evaluate` tool could not run on `spark` (`bwrap` cannot create its network namespace
  and the sandbox command expects `/lib64`); `station_up.sh` + `eval_runner.py` were used instead.

## Next step

The task-local 5.1 port, task spec, sealed partitions and station backend now exist.  The next open work is the
sandboxed campaign/long-horizon evaluation on a Linux coordinator host, the InSpatio dataset import, and the StarVLA
pi0.5 policy runtime/package.
