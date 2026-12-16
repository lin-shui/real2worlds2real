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

The positive judge case was reached in a standalone env test; a scripted expert-replay policy later reached success
through the station (see the expert and scripted-rollout results above).

## Official campaign sandbox on `ai-silk`

`spark` cannot run the trunk's bubblewrap sandbox (AppArmor restricts unprivileged user namespaces, `/lib64` is absent,
there is no sudo and no `socat`).  An x86_64 Linux host `ai-silk` was prepared as coordinator; it has working
unprivileged user namespaces, `/lib64`, Python 3.11 with numpy, and SSH access to `spark`.

- A user-space conda env `/home/lilin/anaconda3/envs/astra` was created with Python 3.12, numpy 2.5.5 and
  bubblewrap 0.13.1; `bwrap --unshare-all` works there.
- The station root was installed on ai-silk, the sealed partitions/token were copied from spark, and the site `hosts`
  entry points at the spark station root over SSH (one slot).  Because GB10 `nvidia-smi` returns `[N/A]` for memory
  queries, the ai-silk station-root host entry uses `gpu: null` while keeping the slot limit at 1.
- A one-start smoke site (`development: [51]`) and binding were created, campaign `ps` / run `smoke` was
  initialized, the scripted replay candidate was placed in its workspace, and the official tool path ran:
  `astra_station exec --tool evaluate --args '{"candidate":"replay51","starts":"dev"}'`.
- The adapter started the station on spark through SSH, ran `eval_runner.py` inside `bwrap`, and returned success
  `1/1` for id 51 (135 steps, 1.6 min wall, `dev_evaluations: 1`).  The candidate registration was manual because no
  method tool creates a hand-authored scripted policy; the `evaluate` adapter, sandbox, station launch and accounting
  were the official ones.  The smoke used the task's normal 1200-step limit.

The full 15-start dev split was then evaluated through the same official path:

- InSpatio's expert completed all 15 dev seeds (ids 51-65) at attempt 0: 15/15 strict success, 167-240 rows each.
- A test-only replay fixture keyed on the initial head image (all 15 image matches were correct) was placed in the
  campaign workspace and evaluated with `astra_station exec --tool evaluate ... starts=dev`.
- The first run returned `success 14/15` (`dev_evaluations: 1`, 19.2 min wall).  Ids 51-59 and 61-65 ended with
  `success`; id 60 ended with term `settled` after 164 steps: the evaluation predicate became true, then the final
  check after the settle hold was false.
- Analysis of id 60: the evaluation predicate was true from step 164 onward; holding the action from step 164 for
  `settle_s` made the final `fingers_free` check false, while holding the step-165 action made the final check true.
  InSpatio's synchronous policy checks before each 15-step chunk, so it would stop at step 165.  The backend now
  evaluates the predicate every 15 control steps by default (matching the pi0.5 synchronous `execute_horizon`), with
  `--piper-success-check-steps` for other horizons.
- Re-running the official full 15-start evaluation with the same fixture gave `success 15/15` (`dev_evaluations: 1`,
  median 150 steps, 20.1 min wall); the earlier 14/15 result remains in the campaign ledger.
- This is a fixture for station/judge integration validation, not a general policy or a result eligible for freezing.
  The cadence alignment removed the id-60 termination artifact by matching InSpatio's documented chunk-boundary check;
  it does not change the success predicate.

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
- A full 15-start development evaluation by a learned/general policy; the 15-start fixture run is 15/15 after the
  cadence alignment.  The sandbox remains unavailable on spark itself; ai-silk is the working coordinator.
- The production agent loop with a method-generated candidate; the fixture candidates were registered manually.

## Next step

The task-local 5.1 port, task spec, sealed partitions and station backend now exist; the official sandboxed `evaluate`
tool runs from an ai-silk coordinator against the spark station, and the test-only 15-start dev fixture is 15/15 after
aligning the success-check cadence.  The next open work is a learned/general 15-start evaluation, the InSpatio dataset
import, and the StarVLA pi0.5 policy runtime/package.
