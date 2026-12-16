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

On 2026-12-16 the missing base weights and tokenizer were downloaded from ModelScope, and a
provisional StarVLA/pi0.5 training path was exercised on `spark`.

- **Base weights:** `lerobot/pi05_base` from ModelScope (`model.safetensors`, 14,467,165,872 bytes,
  SHA-256 `0eb11ca9587678c1d2ef8cf32807c29f8ce53a2bfdfc1aa4a4c96f16fca59b0f`).  This is the public
  LeRobot pi0.5 base, not the 16.6 GB `pi05_base_starvla/fp32` file named by InSpatio.  A key/shape
  check against StarVLA's `PI05` model built with the InSpatio settings (`discrete_state_input:
  true`, `action_horizon: 30`, 32-D action/state space) matched all 812 checkpoint tensors; loading
  the file through `load_pretrained_checkpoint` reported 813/813 tensors loaded, with no missing,
  unexpected or shape-mismatched keys, and the shared `embed_tokens` weight recovered from
  `lm_head`.  The file can therefore be passed directly as `trainer.pretrained_checkpoint`; no
  conversion step was needed.  The model card declares the Gemma license; use remains subject to
  its terms.
- **Tokenizer:** `keithyc/paligemma_tokenizer` from ModelScope (`tokenizer.model`, 4,264,023 bytes,
  SHA-256 `8986bb4f423f07f8c7f70d0dbe3526fb2316056c17bae71b1ea975e77a168fc6`).
- **Source and environment:** the pinned upstream StarVLA commit
  (`eb4511803ed87c3f85b3791160d3005e6c0d9c2b`) is checked out at `/home/liaoheng/starVLA` on
  `spark`.  A provisional Python 3.11 virtual environment at `/home/liaoheng/venvs/starvla` uses the
  GB10-capable torch 2.9.0+cu130, torchvision 0.24.1, transformers 4.57.6 and accelerate 1.5.2,
  with additional pinned dataloader packages.  This is not the pinned torch 2.6 / flash-attn
  environment from StarVLA's requirements: flash-attn and DeepSpeed are not installed, and
  DeepSpeed is disabled with `STARVLA_DISABLE_DEEPSPEED=1` for the single-GPU smoke.
- **Training smoke:** with the one-episode dataset and its InSpatio view, a two-step run
  (`run_id=smoke_pi05`, batch size 1 due to other tenants using GPU memory) completed and wrote
  checkpoints and `final_model`.  A single-GPU training run with the recipe's batch size 10
  exhausted the 119.7 GB card while other processes were resident, so batch size 1 was used.
  The default `save_format: safetensors` failed on the tied `embed_tokens`/`lm_head` tensors when
  DeepSpeed was disabled; the smoke used `trainer.save_format=pt`.  InSpatio export then converted
  the checkpoint into a policy package at
  `/home/liaoheng/piper-site/starvla_packages/smoke_pi05-final`.  The package has not yet been
  served or evaluated.  The two-step, one-episode run is plumbing evidence only, not a policy
  quality result.

## Current blockers / decisions needed

1. Dataset scale: the public InSpatio trajectories are still absent, and the one-episode clean
   collection is only a smoke.  A usable training/validation set must be self-collected through the
   5.1 port or supplied by the operator.
2. Training environment: decide whether the provisional torch 2.9/no-DeepSpeed environment is
   acceptable for this branch or a pinned StarVLA environment (torch 2.6, flash-attn, DeepSpeed) is
   required.  The tied-weight `safetensors` save path also needs a supported resolution (DeepSpeed
   or an explicit compatibility change) before the recipe can use its default `safetensors`
   checkpoint format.
3. Campaign integration remains: dataset import/registration, serving the exported package, and a
   learned/general 15-start dev evaluation.  The smoke package must not be evaluated as a policy
   result.
