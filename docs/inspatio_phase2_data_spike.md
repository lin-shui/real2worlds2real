# InSpatio PiPER data and StarVLA availability check

Status of the Phase 2 inputs (dataset and pi0.5 training/serving) after the task-local 5.1 port.
All simulator work in this note ran on `spark` (Isaac Sim 5.1); the coordinator sandbox for the
official station tool is on `ai-silk`.

## Public dataset status

The public ModelScope dataset revision
`c6a0a7d62088832e74a116a05c80b7a420aa58dc` (`InSpatio/R2S2R`) contains the object packages and a
`lerobot/` directory.  Its `lerobot/README.md` states that robot demonstration trajectories are not
yet included in this release; only the object catalog is available.  Hugging Face was unreachable
from both hosts during the check.  Therefore the public repository does **not** currently provide a
LeRobot PiPER training set to import.

## Collection on the 5.1 port

A one-episode smoke collection was run from the pinned InSpatio checkout with the staged public
workcell (`obj_000004`, `visual_mode=clean`, `pick_place_basket_workspace`, seed 0):

- `plan`: 1 episode spec (needed a small wrapper because `collect plan` imports the task config
  before starting the app; `pxr` is only available after app startup on 5.1);
- `physics`: expert success, 1 attempt, 189 rows;
- `render`: 189 frames, 55.8 s, accepted;
- `finalize` + `dataset validate`: one LeRobot v2.1 episode, 189 frames at 20 Hz, three H.264
  camera videos; validation exited 0.

The smoke dataset is outside the repository at
`/home/liaoheng/piper-site/collect_smoke_dataset` on `spark`; the run and plan are under
`/home/liaoheng/piper-site/collect_smoke`.  The task-local plan wrapper is
[collect_plan_5_1.py](../tasks/piper_pick_place_basket/compat/collect_plan_5_1.py).  `physics` and
`render` run through the patched InSpatio CLI with the shared Isaac Sim 5.1 launcher; `finalize`
needs an environment with `pyarrow` (it was run in the `long` environment).

This is a smoke dataset only; it is not a training set and was not used to claim policy quality.

## StarVLA / pi0.5 environment

- `spark` has no `starVLA` package in the current environments (`robodojo` has torch 2.9 but no
  StarVLA; the `py310` environment has no torch).  A local XPolicyLab checkout contains a
  RoboDojo-targeted StarVLA source tree, but not a pi0.5 base checkpoint for InSpatio.
- The pinned upstream StarVLA commit (`eb4511803ed87c3f85b3791160d3005e6c0d9c2b`) is reachable by
  SSH from the Mac, but no trained pi0.5 weights were found on the hosts.
- The InSpatio training configuration expects the 16.6 GB `pi05_base_starvla/fp32/model.safetensors`
  and the PaliGemma tokenizer, plus the StarVLA environment (Python 3.10, torch 2.6, flash-attn and
  its dependencies).  A host-local `/home/liaoheng/models/pi05-libero-130` (7.0 GB) exists on spark;
  it is a LIBERO checkpoint, not the InSpatio base, and was not used as a substitute.
- The InSpatio training recipe also requires a LeRobot v2.1 dataset with the 20 Hz, 14-D,
  three-camera interface; the one-episode smoke collection is too small for a meaningful pi0.5 run.

## Current blockers / decisions needed

1. Dataset: decide whether to self-collect a usable set with the 5.1 port (for example a small
   training/validation set across public objects) or obtain the InSpatio training data/weights from
   an operator.
2. StarVLA environment: create a dedicated Python 3.10 environment with the pinned StarVLA,
   torch/torchvision, flash-attn and the tokenizer; this is independent of the 5.1 station
   environment.
3. Base weights: obtain the pi0.5 base checkpoint (and tokenizer) or confirm whether an available
   checkpoint is acceptable.  No weights have been downloaded or substituted.
4. Only after those inputs exist can the campaign register a dataset, train/export a pi0.5
   candidate and run a learned/general 15-start dev evaluation.
