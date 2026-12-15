# Extending the trunk

The trunk (this repository's station path) is task-free and method-free on purpose.  A new branch, simulator, robot,
policy family, dataset format or external engine joins through one of the seams below; nothing in the controller names a
branch, a task, a robot or a model family.

| Seam | What it is | Where it lives |
|---|---|---|
| Task directory | task spec, docs, data pointer, station backend, sealed partitions, real chain | task registry (`tasks_dir`), outside this repository |
| Method tool | manifest + adapter + receipt | `policy_development/configs/station/tools/`, `extra_tools_dirs` or an extension's `tools` |
| Policy interface | station `info()` contract and the policy's observation/action mapping | task's `policy_io.interface`, station backend/factory, candidate runtime |
| Candidate | self-contained policy or program directory | campaign workspace `candidates/` |
| Dataset | recorded or imported episodes with format/metadata | campaign workspace `datasets/` |
| Extension manifest | branch index: tool directories, entrypoints, contracts | site `extension_dirs` (`astra_station_extension_v1`) |
| Site file | hosts, compute entries, task/tool/library directories, sandbox rules | site JSON |

## Protocol ownership

Do not define a third protocol when integrating a branch.

- **Trunk-owned:** task spec and binding, the station wire protocol and `info()` contract, tool manifests and receipts,
  the campaign ledger and sealed evaluation, the candidate directory, the delivery record and `real.handoff`.  Use them
  as they are; interface-specific facts the fixed fields do not carry are `info()` extras, not wire changes.
- **Branch-owned:** the branch's policy I/O, dataset format, model/package format and policy server protocol.  Adopt the
  branch's identifiers and field semantics verbatim (for example InSpatio's `piper_dual_qpos_20hz_h30`, LeRobot v2.1
  columns, `state`/`images` observation fields, `PolicyCard` package and `r2s2r serve starvla` protocol).  A branch's
  `policy_io.interface` name is the branch's own identifier, not a new trunk-invented name.
- The task adapter only maps the branch protocol onto the trunk station's array-with-env-axis transport (flattening
  names, task text in `info()["text"]`, etc.); `station_api.md` records the mapping.  Never rename the branch's
  observations/actions into an invented parallel interface or schema.

## 1. Policy interfaces

An interface is a named observation/action contract owned by the trunk (built-ins `cloud_q29`, `state_vector`) or by
the branch that supplies it (for example InSpatio's `piper_dual_qpos_20hz_h30`).  Use the owner's name and field
semantics.  The station states the transport facts in `info()`:

| key | meaning |
|---|---|
| `interface` | the name the task's `policy_io.interface` names |
| `action_dim` | the action vector size |
| `hold` | `measured_joints` (absolute joint targets hold the measured state) or `zero` (delta action) |
| `joint_key` | observation key of the measured joint state on generic joint stations (legacy default `q29`) |
| `proprio` | observation keys to log as proprioception (`q29`, `joint_key`, `palm_pos`, `palm_quat`, ...) |
| `kinematics` | whether the station provides `fk` / `ik` (the default implies `action_dim == 29` for legacy stations) |
| `observation_layout` | names for a `state_vector` observation |
| `joint_step_limit_rad` | optional scalar or per-joint step bound (rad) the recording runner applies to the recorded target |
| image observations | uint8 `(H, W, 3)` arrays with a leading env axis on the wire; the station declares their keys with `info["image_keys"]` (for example `cam_high`, `cam_left_wrist`, `cam_right_wrist`); without a declaration the runner falls back to detecting `rgb` / `rgb_<name>` |

To integrate a branch's policy I/O: keep its protocol and identifier, map its observations/actions to the station
transport in the task backend, and write a policy runtime or package wrapper for it.  The evaluation runner, rollouts,
artifacts and generic real worker read the transport contract from `info`; they need no code change for a new branch
contract.  Built-in trunk contracts are documented in `README.md` and `docs/station_harness.md`; the provisional
generic image/joint transports added during exploration are not a branch protocol.

## 2. Method tools

A tool is one executable method behind a fixed contract, documented in `catalog.py`:

- JSON manifest (`astra_station_tool_v1`): `id`, `family` (any identifier, e.g. `evaluation`, `data`, `imitation`,
  `program`, `rl`, `composition`, or a branch's own family), `description`, `arguments` schema, `adapter` argv and timeout,
  `status`, optional `interfaces` (exact names or glob patterns), `costs`, `cap_key`, `requires_compute`,
  `requires_files`, `pin_files`.
- Adapter: receives `--binding --request --result` and writes an `astra_station_receipt_v1`; it runs on the controller
  host and may call other machines through the site's compute entries or a task's real chain.
- Receipt: `created.candidates`, `created.datasets`, `created.evaluations` and usage facts.

Adding a tool does not require a controller change: put the manifest and adapter in a directory the site loads
(`tools_dir`, `extra_tools_dirs`, or an extension's `tools`).  The catalogs pin every tool manifest and adapter input
(and `pin_files`) when a campaign starts; changing them ends the campaign, which is intentional provenance.

## 3. Candidate packages and policy runtimes

A candidate is a self-contained directory inside the campaign workspace:

- `policy.py` defining `class Policy: __init__(self, info)`, `reset(self, env)` and `act(self, obs) -> (num_envs,
  action_dim)`; or
- `program.py` in the program contract (`station/client/program_runtime.py`).

The sealed evaluation runs candidates in the station sandbox, which has no network.  A learned policy therefore runs
in-process (its runtime and weights are in the candidate, its dependencies in the site's station environment), or a
task's own real chain may talk to a policy server on the robot side.  A branch keeps its own policy package format and
runtime; the wrapper in the candidate restores the branch's observation dictionary from the station arrays.
Candidate receipts may carry optional `format` and `metadata` fields; the campaign keeps them and passes them to later
tool adapters (for example a policy package format, checkpoint hashes, normalization information).

## 4. Datasets

A tool creates datasets through `created.datasets` (name, path, episodes, note plus optional `frames`, `domain`,
`format`, `metadata`).  The campaign pins the directory by tree hash and passes its fields to later tools.  Formats are
open: the trunk does not require a particular episode encoding.  A branch can train from its own format (for example
LeRobot v2.1) as long as the tools it uses and its task documents state the format and the hashes are recorded.

## 5. External branches

Optional: a branch manifest (`astra_station_extension_v1`) indexes an external checkout's tools and commands:

```json
{
  "schema": "astra_station_extension_v1",
  "id": "example_branch",
  "version": "0.1.0",
  "description": "Branch index: tool directories, entrypoints and declared contracts.",
  "source": {"checkout": "third_party/example_branch", "commit": "<pinned>", "license": "Apache-2.0"},
  "tools": ["tools"],
  "entrypoints": {"collect": ["{python}", "{checkout}/collect.py"]},
  "contracts": {"interfaces": ["example_branch_interface"], "datasets": ["lerobot_v2.1"]}
}
```

- Put manifests in a directory named by the site file's `extension_dirs` (relative to the repository root or absolute).
  Each manifest's `tools` paths are relative to the manifest's own directory.
- The catalog adds those tool directories automatically; tool manifests, adapters and `pin_files` are pinned exactly as
  for repository tools.  `entrypoints` and `contracts` are for operators and adapters; adapters that run external code
  should name its files in `pin_files` (or in the adapter's own hashed code).
- `tools`/`entrypoints` are declarative; the trunk never imports the branch's Python code.

## 6. Tasks and real handoff

A task directory carries `task.json` (`astra_station_task_v1`), its documents, data pointer, optional `twin` and `real`
blocks.  The station backend follows `station/server/backend.py`; the twin factory follows
`station/server/twin.py`.  `real.handoff` is either a deliverable `registry` or a package `builder` that receives the
frozen snapshot and must preserve `frozen` under `out/policy` (or the tree-hash check fails).  The generic real worker
(`real_robot/station_worker.py`) runs a frozen policy or program; a task's own deployer/observer can supply its safety
layer and observation construction (do not weaken station-side safety).  `real_validation` stays pending until an
operator reports a real run.

## 7. Site file keys for extensions

```json
{
  "tools_dir": "policy_development/configs/station/tools",
  "extra_tools_dirs": ["/srv/astra/extra-tools"],
  "extension_dirs": ["/srv/astra/extensions"],
  "tool_code": ["policy_development/runtime", "policy_development/station/client"]
}
```

`extra_tools_dirs` and `extension_dirs` are optional; each is a list of directories.  Relative paths resolve against the
repository root.  Everything the site loads is part of the binding identity (the site file is hashed) and the tool
manifests/adapter files are pinned per campaign.

## 8. Adding a branch: checklist

1. Keep the task-specific code in a task directory and adopt the branch's protocol verbatim; do not add branch names or imports to `real2sim/`,
   `policy_development/` or `end_to_end/`.
2. Declare the station observation/action contract in `info()` (section 1) and implement the task backend/factory.
3. Add the method tools as manifests + adapters (section 2); add `pin_files` for external code the adapter runs.
4. Add the policy runtime/candidate packaging and, if needed, a policy-server path for the real chain (section 3).
5. Write the dataset format and provenance into a tool receipt and the task documents (section 4).
6. Prepare sealed partitions in the station root and the task's `real.handoff` chain (section 6).
7. Add tests: interface contract with a fake backend; candidate/dataset round trip; handoff tree-hash parity; the
   existing `cloud_q29`/`state_vector` transport tests remain green.
8. Update the branch manifest, licenses/notices and the environment matrix.

Templates for the manifests are in `policy_development/templates/`.
