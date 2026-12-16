# PiPER pick-and-place task (InSpatio-R2S2R vertical slice)

Task-local integration of InSpatio-R2S2R's PiPER `pick_place_basket` task into the Real2Worlds2Real station protocol,
on **Isaac Sim 5.1 / Isaac Lab 2.3**.  The upstream task targets Isaac Sim 6.2 / Isaac Lab 3.0; the adaptations live
under `compat/` and are applied to the operator's pinned InSpatio checkout, never to this repository's trunk code.

## Contents

| Path | Purpose |
|---|---|
| `task.md` | task description, provenance, scope and open items |
| `station_api.md` | observed arrays, actions, `info()` facts, starts and judge semantics |
| `task.json` | task spec (`astra_station_task_v1`); site-independent, with the InSpatio checkout and asset root supplied by the station host environment |
| `station_backend_piper.py` | station backend mapping the InSpatio task env onto the trunk backend contract |
| `piper_task_cfg.py` | task-local config selecting the public object packages in the staged workcell |
| `compat/apply_inspatio_5_1.py` | applies (idempotently) the 5.1 patch to a pinned InSpatio checkout |
| `compat/inspatio_5_1.patch` | the 5.1 compatibility patch |
| `compat/prepare_workcell_5_1.py` | standardizes camera prim transform ops in the **derived** workcell copy |
| `compat/collect_plan_5_1.py` | starts the Isaac 5.1 app before calling InSpatio's collection planner |
| station data pointer | `station:task_data/piper_pick_place_basket` in the station root; the InSpatio dataset import is still pending |

## Setup on an Isaac Sim 5.1 host

1. Check out InSpatio-R2S2R at `1ff29e54c933f2ad3694410fbdd7e030be2dc695`.
2. Apply the compatibility patch:
   ```bash
   python tasks/piper_pick_place_basket/compat/apply_inspatio_5_1.py --inspatio-root "$INSPATIO_ROOT" --check
   python tasks/piper_pick_place_basket/compat/apply_inspatio_5_1.py --inspatio-root "$INSPATIO_ROOT"
   ```
3. Fetch the public objects and stage the workcell with InSpatio's own tools (run in an environment that has `pxr`):
   ```bash
   cd "$INSPATIO_ROOT"
   PYTHONPATH="$INSPATIO_ROOT/src" python -m r2s2r.cli assets fetch --source ms --ids obj_000001 ... --root "$DATA_ROOT"
   PYTHONPATH="$INSPATIO_ROOT/src" python tools/collect/stage_paper_objects.py \
       --station stations/piper_dual --root "$DATA_ROOT" --subset ids --ids obj_000001 ... \
       --out "$PIPER_ASSET_ROOT"
   ```
4. Prepare the derived workcell cameras (run with the Isaac Sim 5.1 launcher; required by Lab 2.3's Camera sensor):
   ```bash
   isaaclab.sh -p tasks/piper_pick_place_basket/compat/prepare_workcell_5_1.py \
       --headless --asset-root "$PIPER_ASSET_ROOT"
   ```
5. Set `INSPATIO_ROOT` and `R2S2R_ASSET_ROOT` for the station host (for example in the installed station root's
   `sim/server/station_host.env`), then create the sealed partitions for the station:
   ```bash
   python policy_development/station/server/partitions.py \
       "$STATION_ROOT/sim/sealed/piper_pick_place_partitions.json"
   ```
   Start the station with the site's normal launcher.  The task spec is `task.json`; it carries no machine-specific
   paths.  Create the station data directory `$STATION_ROOT/task_data/piper_pick_place_basket` and populate it when the
   InSpatio dataset is imported.

The backend reads `INSPATIO_ROOT` and `R2S2R_ASSET_ROOT` from the station `env` or from the corresponding
`--piper-*` arguments.

## Collection smoke on 5.1

`r2s2r collect plan` imports the task config before starting the app; on 5.1 it is wrapped so the app is up
before `pxr` is imported:

```bash
isaaclab.sh -p tasks/piper_pick_place_basket/compat/collect_plan_5_1.py --headless \
    --inspatio-root "$INSPATIO_ROOT" --asset-root "$R2S2R_ASSET_ROOT" \
    --run /path/to/run --task pick_place_basket_workspace --count 1 --seed 0 \
    --only visual_mode=clean
```

Then run the patched InSpatio `physics` and `render` stages with the 5.1 launcher, and finalize in an environment
with `pyarrow`.  A one-episode smoke run completed on `spark` (189 rows, all three cameras, accepted, validated).
The public ModelScope `lerobot/` directory does not yet contain trajectories, and the StarVLA/pi0.5 environment and
base weights are still missing; see [docs/inspatio_phase2_data_spike.md](../../../docs/inspatio_phase2_data_spike.md).

## Interface in one line

20 Hz, 14-D absolute dual-PiPER joint targets; observations `state` (14-D qpos) + `cam_high`, `cam_left_wrist`,
`cam_right_wrist` (480x640 RGB); interface name `piper_dual_qpos_20hz_h30`; hold = measured joints; hidden judge is the
InSpatio task's evaluation check.  See [station_api.md](station_api.md).

## What was verified

On `spark` (aarch64, NVIDIA GB10, Isaac Sim 5.1.0, Isaac Lab 2.3 extension, torch 2.9):

- Task env build, reset, stepping, `eval_success()` call and the three-camera render under 5.1 (compatibility spike).
- A positive judge case: placing the object on the basket floor and settling made `eval_success()` return
  `success=True` (standalone env test; not a policy rollout).
- End-to-end station smoke through the trunk station server and client: `info()` fields, `reset_partition` with a
  sealed seed, reset and step, observation shapes (`state` `(1,14)`, three cameras `(1,480,640,3)` uint8), timeout
  outcomes, training reset with automatic `after_train_episodes`, and an `eval_runner.py` hold-policy run with
  artifacts (the smoke used a 5-step limit override so it finished quickly).
- On `spark`, the station was launched from the installed site's `station_up.sh` using `task.json`, with sealed
  partitions (`dev` 15, `unseen` 15, `heldout` 50) and a verified binding.  An InSpatio expert trajectory on sealed dev
  start 51 (188 actions) was replayed as a scripted policy through `eval_runner.py`: the station reported
  `success=true` at step 135 (term `success`, 39.7 s).  For the overlapping 135 steps, the station actions matched the
  expert actions within 5e-6 and the 14-D states within 1.6e-4.
- The official sandboxed campaign tool was validated from an x86_64 Linux coordinator (`ai-silk`): the station root
  was installed there, bubblewrap was installed in a user-space conda env (`bwrap --unshare-all` works), sealed
  files were copied from spark, and the site `hosts` entry launched the spark station over SSH.  A one-start smoke
  site (`development: [51]`) and campaign were created and the official
  `astra_station exec --tool evaluate --args '{"candidate":"replay51","starts":"dev"}'` returned `success 1/1`
  (135 steps, `dev_evaluations: 1`).  The hand-authored replay candidate was registered manually; the evaluate
  adapter, bubblewrap sandbox, remote station launch and accounting were the official path.
- All 15 dev seeds (ids 51-65) were solved by the InSpatio expert at attempt 0 (15/15 strict success, 167-240 rows).
  A test-only dev-start image-lookup replay fixture was evaluated on the full 15-start dev split through the official
  tool.  The first run returned `14/15` (id 60 term `settled` at 164 steps); analysis showed that stopping at step 164
  and holding that action failed the final `fingers_free` check while holding the step-165 action succeeded, matching
  InSpatio's 15-step chunk-boundary checks.  The backend now defaults to a 15-step success-check cadence; the rerun
  returned `15/15` (`dev_evaluations: 1`, median 150 steps, 20.1 min).  The fixture is not a general policy and was
  not used to freeze a candidate.

The formal parity/acceptance checks are still open: positive-case judge parity against upstream 6.2, dynamics and
camera pixel parity, the InSpatio dataset import, policy runtime/package (`pi05`), and real-robot preparation.
The task spec declares both `policy` and `program` deliverables; the program path is not yet exercised by the smoke
tests.
The sandboxed campaign tool does not run on `spark` itself (`bwrap` cannot create the required network namespace there
and the sandbox command also expects `/lib64`); the coordinator setup above supplies that environment.  On the GB10
station host, `nvidia-smi` returns `[N/A]` for memory queries, so the coordinator's host entry sets `gpu: null` and
relies on its single-slot limit instead of the memory pre-check.

## Tests

Engine-independent contract tests (no GPU, no Isaac Sim):

```bash
python -m unittest discover -s tasks/piper_pick_place_basket/tests -v
python -m unittest discover -s policy_development/tests -v
```

The Isaac Sim 5.1 env/judge and station-server smoke tests were run on the simulator host as described above; they are
not part of the local CPU test suite.

## License / attribution

InSpatio-R2S2R is Apache-2.0.  This directory carries adapters and a compatibility patch for it, not a copy of the
branch; keep InSpatio's `LICENSE` and `NOTICE` with any distribution that includes that code.
