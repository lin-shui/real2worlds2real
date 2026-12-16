# Merging InSpatio-R2S2R into Real2Worlds2Real

Working plan for combining the two systems.  The trunk is this repository; InSpatio-R2S2R is the first complete
vertical slice absorbed through existing boundaries.

## Decision

- **Trunk: Real2Worlds2Real.**  It keeps the agentic decision loop, the broad real2sim reconstruction (objects, scenes,
  deformables, physics calibration), the station/sealed-evaluation/handover contracts, and the task-independent core.
- **InSpatio-R2S2R is a pinned external engine, not a code merge.**  It supplies a task directory (PiPER dual-arm
  `pick_place_basket`), simulated data collection with Rich DR, StarVLA/pi0.5 training and serving, policy packages,
  ROS 2 deployment, station safety, tests and public assets.  Its own `real2sim` engine is not copied into this
  repository.
- **The boundary stays a file/CLI contract.**  `real2sim/`, `policy_development/` and `end_to_end/` remain task-free.
  All PiPER-specific code lives under the task directory; the external engine keeps its own Python environments and the
  simulation uses the shared Isaac Sim 5.1 stack (see Simulation stack).
- **Nothing is weakened.**  Hidden judges, one sealed evaluation, hash-bound frozen candidates, `real_validation:
  pending`, and the station-side safety layer (limits, watchdog, e-stop, staged release) stay in force.

## Protocol ownership

Only two protocol families are used; the integration must not define a third one.

- **Trunk protocols, used as written:** task spec and binding, the station wire protocol and `info()` contract, tool
  manifests and receipts, the campaign ledger and sealed evaluation, the candidate directory (`policy.py`/`program.py`),
  the delivery record and `real.handoff`.  Interface-specific facts that the fixed fields do not carry are `info()`
  extras; they do not change the wire protocol.
- **Branch protocols, used verbatim for the PiPER slice:** InSpatio's LeRobot v2.1 dataset schema, observation
  dictionary (`state`, `images` with `cam_high`, `cam_left_wrist`, `cam_right_wrist`, `prompt`), 14-D absolute joint
  targets at 20 Hz with 30-step chunks, `PolicyCard`/`card.json` package, policy server protocol and deploy
  runtime/safety.  The PiPER task's `policy_io.interface` uses InSpatio's identifier `piper_dual_qpos_20hz_h30`; do not
  rename its observations or actions into a new interface.
- The station adapter only flattens the branch's observation into the trunk's array-with-env-axis wire (for example
  `state`, `cam_high`, `cam_left_wrist`, `cam_right_wrist`, with the task text in `info()["text"]`); the task's
  `station_api.md` records the mapping.  The provisional generic image/joint names explored earlier are not the PiPER
  contract.

## Simulation stack

- **All simulation runs on the trunk's tested stack: Isaac Sim 5.1 / Isaac Lab 2.3, Python 3.12.**  This merge does not
  install Isaac Sim 6.2.
- InSpatio upstream targets Isaac Sim 6.2 / Isaac Lab 3.0.  Its PiPER task pieces (task configuration, success check,
  layout and randomization terms, workcell/robot/camera setup, collection/evaluation loop) are ported into
  `tasks/piper_pick_place_basket/` on Lab 2.3, not into the trunk core or upstream.  Its policy I/O, LeRobot dataset,
  `PolicyCard` package and deploy protocols stay unchanged.
- A compatibility spike comes first: build the PiPER scene, load the assets, reset on fixed layouts and run the success
  check under 5.1; record every API difference.  Validate observation shapes and the hidden judge against InSpatio's
  reference on fixed cases.  Report the result as a 5.1 port, not as InSpatio's validated 6.2 environment.
  **Status: first spike done on `spark`** — physics env, reset, stepping, `eval_success` call and three-camera render
  all ran under Isaac Sim 5.1; API and quaternion-convention differences are listed in
  [inspatio_5_1_compat_spike.md](inspatio_5_1_compat_spike.md) with the task-local patch
  [inspatio_5_1.patch](../tasks/piper_pick_place_basket/compat/inspatio_5_1.patch).  Judge parity and dynamics/camera
  parity are still open.  The first task-local station backend now lives in
  [tasks/piper_pick_place_basket](../tasks/piper_pick_place_basket/README.md); its station smoke passed on `spark`
  (info, sealed reset, step, camera shapes, timeout, training reset, eval-runner artifacts) and the judge's positive
  path was reached by placing the object in the basket.  The task spec `task.json`, sealed partitions and a verified
  binding were created on `spark`; an InSpatio expert trajectory replayed as a scripted station policy reached
  `success=true` on sealed dev start 51 (135 steps).  The 5.1 expert now runs after the pinocchio 2.7 frame fallback.
  The official sandboxed `evaluate` tool now runs with an ai-silk x86_64 coordinator (user-space bubblewrap) and the
  spark station over SSH; a one-start smoke site returned `success 1/1` at 135 steps.  Judge/trajectory/camera parity
  with the upstream 6.2 reference and a full 15-start evaluation by a learned/general policy are still open.  The
  expert solved all 15 dev seeds at attempt 0; a test-only image-lookup replay fixture scored `15/15` on the full
  15-start official evaluation after the backend's success-check cadence was aligned to InSpatio's 15-step
  chunk-boundary check (the initial run was `14/15`, with id 60 ending `settled`).
- If an API difference blocks the port, report the concrete blocker before changing the simulation stack.
- InSpatio's workcell assets, its published LeRobot data and the StarVLA training/serving stack do not depend on the
  simulator version; use them in the shared environment once the task port is validated.

## Trunk extension layer

The trunk stays branch-agnostic through explicit, tested seams; see
[policy_development/docs/extending.md](../policy_development/docs/extending.md):

- **Interfaces** are named by their owner (the trunk's built-ins, or the branch's own contract such as InSpatio's
  `piper_dual_qpos_20hz_h30`); the station states the transport facts in `info()` and tool manifests match the name
  (or a glob).
- **Method tools** have an open `family` identifier, can be loaded from `extra_tools_dirs` or extension manifests, and
  can pin external engine files with `pin_files`.  Receipts preserve optional candidate/dataset `format` and `metadata`.
- **Branch manifests** (`astra_station_extension_v1`, site `extension_dirs`) index an external checkout's tools,
  entrypoints and contracts without importing its code into the trunk.
- **Task directories, candidate packages and `real.handoff`** remain the per-task/per-branch seams.

## Target layout

```
real2worlds2real/
  real2sim/                         # core, unchanged in its task-free contract
  policy_development/               # core: station, campaign, tools, sealed evaluation, handoff
    runtime/                        #   branch policy runtimes (StarVLA now, Phycoder later)
    configs/station/tools/          #   new tool manifests (collect/train/package)
    station/client|server/          #   array transport for branch-defined observations/actions
  end_to_end/                       # core: chain / oversight / harness
  third_party/inspatio-r2s2r/       # pinned InSpatio checkout (submodule or pinned clone), own envs
  tasks/piper_pick_place_basket/    # task directory (not core)
    task.json / task.md / station_api.md
    station_backend_piper.py        # wraps the InSpatio task environment as a station TaskBackend
    real/                           # ROS 2 deploy config, observer, handoff builder, operator protocol
    docs/                           # data, OOD split mapping, real test protocol
  docs/merge_inspatio_plan.md       # this plan
```

## Interfaces and contracts

### Policy observation/action (InSpatio `piper_dual_qpos_20hz_h30`)

The PiPER task adopts InSpatio's policy I/O and package protocol unchanged:

- observations: `state` (14-D qpos: left joints 0-5, left gripper 6, right joints 7-12, right gripper 13; joints in
  radians, grippers in metres) and `images` `cam_high`, `cam_left_wrist`, `cam_right_wrist` (480 x 640 x 3); the task
  text is the prompt;
- actions: 14-D absolute joint targets (`action.semantics = absolute_qpos`) at 20 Hz, with 30-step chunks (1.5 s);
  hold = measured joints;
- package: InSpatio's `card.json` (`PolicyCard`) plus the StarVLA package layout (config, statistics, tokenizer,
  safetensors weights); the policy server protocol stays InSpatio's `r2s2r serve starvla`;
- dataset: LeRobot v2.1 with the columns in InSpatio's `docs/collect/dataset.md` (three cameras, 14-D qpos state and
  action, 20 Hz, sidecar provenance);
- trunk binding: the task's `policy_io.interface` is InSpatio's `piper_dual_qpos_20hz_h30`; tools list that name.  The
  station backend returns the same fields as flat arrays (`state`, `cam_high`, `cam_left_wrist`, `cam_right_wrist`)
  because the trunk's station wire transports arrays with a leading env axis; task text goes in `info()["text"]` and
  `info()` reports `action_dim: 14`, `hold: "measured_joints"`, `control_hz: 20`.  The policy runtime reconstructs
  InSpatio's observation dictionary and uses InSpatio's policy client.  `station_api.md` records this mapping.

The trunk's existing contracts (`cloud_q29`, `state_vector`) stay unchanged.

### Datasets

- InSpatio's collection produces LeRobot v2.1 episodes (3 cameras, 14-D qpos/action, 20 Hz, Rich DR variants).
- A station tool adapter runs the PiPER collection task ported to the shared 5.1 stack (or imports InSpatio's published
  LeRobot dataset) and registers the result as a campaign dataset with path, hashes, source and configuration.
  Collection cost is stated and accounted for (for example through the training-episode budget or a declared collect
  budget), never silently free.
- The central `real2sim` twin route and InSpatio's world packages coexist: a twin routes through
  `new-twin-task`; the PiPER workcell routes through the task directory.

### Evaluation splits

InSpatio's three protocols map to this repository's binding splits:

| InSpatio protocol | Station split | Note |
|---|---|---|
| In-distribution (ID) | `development` | open starts for every candidate |
| Environment OOD | `unseen_check` | run once before freezing |
| Object OOD | `sealed` (held-out) | one sealed evaluation, coordinator only |

Sealed start files live in the station root (`sealed_files`), never in the repository.  The task documents the mapping
in `station_api.md`; the hidden judge uses the task's own `eval_success` rule.

### Policy packages and handoff

- A frozen candidate is a self-contained directory (config, `policy.py` runtime, weights, normalization, policy card,
  checksums).  The station environment runs it in-process inside the sandbox; the sandbox network stays unshared.
- Server mode (the InSpatio policy endpoint) is for the real robot station, where the policy client talks to
  `r2s2r serve starvla` under InSpatio's own runtime supervision.
- The task's `real.handoff` builder wraps the frozen tree into an InSpatio-consumable policy package and copies the
  frozen tree byte-for-byte under `policy/`, so the campaign's tree-hash check passes.
- The real chain is InSpatio's PiPER runtime: ROS 2 Jazzy, station-side safety independent of policy/server, staged
  release shadow -> low-speed supervised -> normal.  Real results are attributed observations written by the operator;
  the harness keeps `real_validation: pending` until then.

## Phases

### Phase 0 - boundary and dependencies (0.5-1 week)

- Pin InSpatio and StarVLA revisions; write the environment matrix (controller 3.12, station/sandbox environment with
  the policy stack, Isaac Sim 5.1 / Isaac Lab 2.3 simulation host, PiPER station Python 3.12 + ROS 2 Jazzy).
- Register InSpatio through an `astra_station_extension_v1` manifest in the site's `extension_dirs`: its tool
  directories, entrypoints and declared contracts; its adapters pin the external engine files they run.
- License and notice audit: InSpatio is Apache-2.0; keep NOTICE headers; datasets, textures and weights stay external
  unless their terms allow redistribution.
- Confirm the module reuse list and the explicit non-reuse list (InSpatio `real2sim`, vendored upstream frameworks).
- Deliverable: dependency/environment matrix, license register, module map.
- Exit: both checkouts build and run their own checks unchanged; InSpatio checkout is pinned.

### Phase 1 - PiPER task in the station (2-3 weeks)

- Map InSpatio's observation/action contract into the PiPER task backend without renaming its fields or defining a new
  interface protocol: flat station arrays `state`, `cam_high`, `cam_left_wrist`, `cam_right_wrist`; `info["text"]` for
  the prompt; `action_dim: 14`, `hold: "measured_joints"`, `control_hz: 20`; 14-D absolute actions; 30-step chunks stay
  policy-side.  The station transport already carries arbitrary arrays; extra info keys are interface extras, not a new
  protocol.
- Write `station_backend_piper.py` wrapping the InSpatio `pick_place_basket` environment behind `TaskBackend`:
  `reset`, `step`, `observe`, `outcomes`, `info`, hidden `measure()["success"]`; run it in the shared Isaac Sim 5.1 /
  Isaac Lab 2.3 environment.  The backend wraps the task-local 5.1 port of InSpatio's PiPER task (upstream targets
  6.2); complete the compatibility spike and record the API differences first.
- Create the task directory (`task.json`, documents, data pointers) and the sealed partition file.
- Smoke test with a scripted policy: station client -> `eval_runner` -> artifacts (three cameras, 14-D targets,
  hidden judge).  Compare one seed against InSpatio's own evaluation check.
- Exit: station starts on the simulation host; dev evaluation completes; artifacts are complete; no InSpatio task
  logic was modified.

### Phase 2 - data and pi0.5 at the station (2-4 weeks)

**Data/StarVLA inputs status (2026-12-16):** the public ModelScope `lerobot/` directory does not yet contain
trajectories (only object packages), so there is no published LeRobot training set to import.  A one-episode smoke
collection through the 5.1 port succeeded (plan/physics/render/finalize, 189 frames, three cameras, validated).
The ModelScope `lerobot/pi05_base` checkpoint and `keithyc/paligemma_tokenizer` were downloaded and verified against
StarVLA's `PI05` model (813/813 tensors loaded, no missing or shape-mismatched keys); a provisional Spark environment
then completed a two-step, one-episode training smoke with batch size 1 and exported a package.  This is plumbing
evidence only: it has not been served or evaluated, the default tied-weight `safetensors` save failed without
DeepSpeed, and the recipe's batch size 10 did not fit alongside other GPU tenants.  A dataset of usable size, a
decision on the training environment, and campaign registration/serving remain.  See
[inspatio_phase2_data_spike.md](inspatio_phase2_data_spike.md).

- `collect_pi05` tool adapter: run the PiPER collection task ported to the shared 5.1 stack (Rich DR / selected
  variant), or import InSpatio's published LeRobot dataset; register the dataset with provenance.
- `train_starvla` tool adapter: train/export pi0.5 with StarVLA's `piper_dual_qpos_20hz_h30` recipe on the GPU host;
  produce a self-contained candidate.
- `runtime/starvla_policy.py`: three-camera observation mapping, 14-D state, 30-step chunks executed over the station
  rate, per-env queues, inactive rows held.  Works in-process in the sandbox; optional server mode for the robot.
- Evaluate pi0.5 on dev and compare one baseline (scripted policy or CaP).
- Exit: campaign registers the dataset, trains/exports a candidate, evaluates it, artifacts include all cameras;
  numbers agree with InSpatio's independent evaluation on the same layouts within stated tolerance.

### Phase 3 - sealed evaluation and the chain (1-2 weeks)

- Map splits as in the table above; create sealed starts in the station root.
- Run `astra_e2e.chain` through observation provenance, station task, binding, campaign, freeze, unseen check, one
  sealed evaluation and `real_preparation`.
- Exit: sealed evaluation runs once; frozen tree hash matches before and after handoff; report states
  `validation_scope: simulation_twin`, `real_validation: pending`.

### Phase 4 - real handoff and PiPER deployment (2-3 weeks, operator time included)

- Implement the task's `real.handoff` builder; validate the frozen-tree copy.
- Wire InSpatio's PiPER ROS 2 station and safety as the task's real chain; document the operator protocol and stop
  conditions; retain staged release.
- Operator runs supervised trials; results are recorded as attributed observations, and a follow-up experiment is
  opened in the harness.
- Exit: an operator consumes the handoff package on the robot station, reports the trial outcome, and the harness does
  not change a pending real claim to validated without that report.

### Phase 5 - engineering baseline (parallel, 1-2 weeks)

- Bring InSpatio's test/CI/contract conventions where they fit the trunk: pytest suite, pre-commit, import-boundary
  checks for new task code, dataset/asset hashes, no large binaries in git.
- Extend tests for the PiPER mapping (multi-camera artifacts, 14-D targets), candidate packaging and handoff parity.
- Document the boundary in `AGENTS.md`/READMEs.

### Phase 6 - self-improvement loop and Phycoder (after the MVP)

- Use real failure records from the operator to correct the twin/physics and collect simulated recovery data (DAgger
  style) under the existing evidence rules (hypothesis, control, keep old results).
- Extend the skill set/experience library with the PiPER collection, training, evaluation and deployment workflow.
- Add Phycoder as another image-policy method when its code/weights are available, evaluated under the same sealed
  protocol against pi0.5.  Its RL training can use `research_session` or a dedicated tool.

## Reuse map from InSpatio-R2S2R

| InSpatio asset | Use in this repository |
|---|---|
| `src/r2s2r/tasks/pick_place_basket/`, `stations/piper_dual/` | task directory sources; environment and robot definitions |
| `src/r2s2r/collect/`, `src/r2s2r/datasets/`, Rich DR task configs | collection tool adapter; LeRobot datasets |
| `src/r2s2r/train/starvla/`, `src/r2s2r/policies/starvla/`, `src/r2s2r/serve/` | train/export/serve adapters and starvla policy runtime |
| `src/r2s2r/eval/` (ID / environment OOD / object OOD) | split mapping and comparison protocol |
| `src/r2s2r/deploy/`, `src/r2s2r/hardware/piper/ros2/` | real chain: runtime, safety, observer, ROS 2 |
| `tests/`, `src/r2s2r/contracts/` | testing and contract conventions to adopt |
| `manifests/`, Hugging Face/ModelScope assets | external data and assets, fetched and verified, not committed |
| **Not reused**: InSpatio `real2sim` engine, its full CLI orchestration, vendored upstream frameworks | keep this repository's real2sim and pin upstreams |

## Risks

| Risk | Mitigation |
|---|---|
| InSpatio task targets Isaac Sim 6.2 / Lab 3.0; the merge runs on 5.1 / Lab 2.3 | task-local 5.1 port under `tasks/piper_pick_place_basket/`; upstream untouched; compatibility spike first; parity tests on observation shapes, fixed layouts and the success check; report a concrete blocker if an API difference prevents the port |
| sandbox has no network | in-process policy runtime in the sandbox; policy server only on the robot side; never relax the sandbox |
| 14-D/three-camera interface vs legacy q29 | InSpatio's protocol verbatim plus a thin station adapter; legacy contracts unchanged; tests for the mapping |
| large weights in frozen candidates | keep self-contained first; if too large, use a content-pinned external closure with hashes recorded and verified at handoff |
| collection/training cost outside existing budgets | explicit accounting (collect episodes / GPU hours) in the campaign ledger |
| real-robot safety and authorization | InSpatio's station-side safety layer independent of the policy; staged release; operator protocol |
| license/redistribution | Apache-2.0 notices; assets/weights kept external unless terms allow; `NOASSERTION` isolated |
| drift from pinned InSpatio | thin adapters only; patches upstream; pin the commit |

## Acceptance summary for the MVP

1. PiPER task serves a station in the shared Isaac Sim 5.1 / Isaac Lab 2.3 environment; the hidden judge is validated
   against InSpatio's success check on fixed cases, and the 5.1 port and its differences are documented.
2. pi0.5 candidate trains/serves from an InSpatio LeRobot dataset and evaluates in the station; three-camera artifacts
   and 14-D targets are present.
3. One sealed evaluation runs after the freeze; the frozen tree hash is preserved through handoff.
4. An operator runs the handoff package on the PiPER station under the documented safety protocol; real results are
   recorded as attributed observations and `real_validation` stays pending until then.
5. Unit/integration tests cover the branch protocol mapping, and the existing `cloud_q29`/`state_vector` paths still pass.
