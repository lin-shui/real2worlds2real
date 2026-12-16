"""PiPER dual-arm pick_place_basket station backend on the Isaac Sim 5.1 stack.

The simulation, task definition, judge and observation fields come from the pinned InSpatio-R2S2R checkout (its
PiPER task is written for Isaac Sim 6.2; the task-local 5.1 compatibility patch must be applied to that checkout).
This module only maps the InSpatio task environment onto the trunk station backend contract:

    observe() gives flat arrays `state` (N, 14), `cam_high`, `cam_left_wrist`, `cam_right_wrist` (N, 480, 640, 3)
    info()    names the branch interface `piper_dual_qpos_20hz_h30`, action_dim 14, hold measured_joints,
              joint_key `state`, image_keys [cam_high, cam_left_wrist, cam_right_wrist], task text
    actions   are 14-D absolute joint targets at 20 Hz (the InSpatio task action contract)
    judge     is the task's `eval_success()` (InSpatio's evaluation check), evaluated by the station only on episode end

The task environment currently serves one station env: the InSpatio task builds one env per SKU and one SKU per task
config, and the public asset setup selects one SKU per station task.  The station's sealed starts are seeds; each seed
reproduces the task's layout/randomization for the fixed SKU.
"""
from __future__ import annotations

import os
import random
import sys
from pathlib import Path

import numpy as np

from server.backend import TaskBackend

# InSpatio simulator camera entity -> InSpatio dataset / policy camera key (the branch protocol names).
CAMERA_KEYS = (
    ("camera_top", "cam_high"),
    ("camera_left_wrist", "cam_left_wrist"),
    ("camera_right_wrist", "cam_right_wrist"),
)
INTERFACE = "piper_dual_qpos_20hz_h30"


class PiperStation(TaskBackend):
    """Station backend for InSpatio's PiPER pick_place_basket task (Isaac Sim 5.1)."""

    runtime = "isaac"
    partition_kind = "piper_pick_place"

    @classmethod
    def add_args(cls, parser):
        parser.add_argument("--piper-inspatio-root", default="", help="pinned InSpatio-R2S2R checkout (or INSPATIO_ROOT)")
        parser.add_argument("--piper-asset-root", default="", help="staged workcell asset root holding assets/asset_manifest.json "
                            "(or R2S2R_ASSET_ROOT)")
        parser.add_argument("--piper-task", default="piper_pick_place_public",
                            help="a registered InSpatio task name; piper_pick_place_public uses the public objects in the "
                                 "staged workcell manifest")
        parser.add_argument("--piper-sku", default="", help="one object ID from the task config's SKUs (default: first)")
        parser.add_argument("--piper-visual-mode", default="clean", help="task visual_mode: clean or random")
        parser.add_argument("--piper-partition-kind", default="", help="sealed partition file kind (default piper_pick_place)")
        parser.add_argument("--piper-max-steps", type=int, default=0,
                            help="override the task's max_episode_s * control_hz step limit (0 keeps the task's limit)")
        parser.add_argument("--piper-success-check-steps", type=int, default=15,
                            help="evaluate the hidden success predicate every N control steps (default 15: the InSpatio "
                                 "pi0.5 synchronous evaluation horizon; 1 checks every step)")

    def __init__(self, args, num_envs):
        if int(num_envs) != 1:
            raise SystemExit("the PiPER station backend currently serves one station env (num_envs=1): the upstream task "
                             "builds one SKU environment per task config")
        super().__init__(args, num_envs)
        self.partition_kind = args.piper_partition_kind or "piper_pick_place"
        self.task = getattr(args, "task", "piper_pick_place")
        inspatio = Path(args.piper_inspatio_root or os.environ.get("INSPATIO_ROOT", "")).expanduser()
        asset_root = Path(args.piper_asset_root or os.environ.get("R2S2R_ASSET_ROOT", "")).expanduser()
        if not inspatio.is_dir():
            raise SystemExit(f"InSpatio checkout not found: {inspatio!r}; pass --piper-inspatio-root or set INSPATIO_ROOT")
        asset_manifest = asset_root / "assets" / "asset_manifest.json"
        if not asset_manifest.is_file():
            raise SystemExit(f"staged workcell asset manifest not found: {asset_manifest}; pass --piper-asset-root or set "
                             "R2S2R_ASSET_ROOT")
        self.inspatio_root = inspatio
        self.asset_root = asset_root
        sys.path.insert(0, str(inspatio / "src"))
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        os.environ["R2S2R_ASSET_ROOT"] = str(asset_root)

        # Imports happen here: serve.py has started the Isaac Sim app before loading this backend class.
        import torch
        from r2s2r.collect.experts.context import EpisodeSpec
        from r2s2r.collect.pipeline.physics import build_env, hold, reset_episode
        from r2s2r.collect.pipeline.robot import load_robot_info
        from r2s2r.datasets.schema import JOINTS
        from r2s2r.simulators.isaac.assets.robots.piper_dual.mdp import state as robot_state
        from r2s2r.tasks.registry import get_task
        import piper_task_cfg  # noqa: F401  (registers piper_pick_place_public)

        self._torch = torch
        self._build_env = build_env
        self._reset_episode = reset_episode
        self._hold = hold
        self._EpisodeSpec = EpisodeSpec
        self._robot_state = robot_state
        self._robot_info = load_robot_info()
        self._joint_names = list(JOINTS)

        self.task_cls = get_task(args.piper_task)
        self.task_cfg = self.task_cls()
        skus = tuple(self.task_cfg.skus or ())
        if not skus:
            raise SystemExit(f"task {args.piper_task!r} has no SKUs in its config")
        self.sku = args.piper_sku or skus[0]
        if self.sku not in skus:
            raise SystemExit(f"SKU {self.sku!r} is not in task {args.piper_task!r}; available: {list(skus)}")
        self.visual_mode = args.piper_visual_mode
        if self.visual_mode not in self.task_cfg.variation.get("visual_mode", ()):
            raise SystemExit(f"visual mode {self.visual_mode!r} is not in the task variation "
                             f"{self.task_cfg.variation.get('visual_mode')}")
        self.variant = {"sku": self.sku, "visual_mode": self.visual_mode}
        self.text = str(self.task_cfg.instruction(self.variant)["en"])

        # InSpatio's closed-loop evaluation builds the env in the physics stage with cameras and then resets each
        # episode with stage="render" (see r2s2r/eval/run.py); mirror that setup.
        self.env = build_env(self.task_cls, self.variant, stage="physics", cameras=True)
        self.env.cfg.success = self.env.cfg.eval_success()
        self.control_hz = float(self.env.cfg.control_hz)
        self.max_episode_steps = int(round(float(self.env.cfg.max_episode_s) * self.control_hz))
        if args.piper_max_steps > 0:
            self.max_episode_steps = int(args.piper_max_steps)
        if args.piper_success_check_steps < 1:
            raise SystemExit("--piper-success-check-steps must be at least 1")
        self.success_check_steps = int(args.piper_success_check_steps)
        self.settle_s = float(self.env.cfg.settle_s)
        self.steps = 0
        self.active = np.zeros(self.num_envs, dtype=bool)
        self.outcome = None
        self.last_action = None
        self.obs = None

    # ------------------------------------------------------------------ station contract
    @property
    def action_dim(self) -> int:
        return 14

    @property
    def max_steps(self) -> int:
        return self.max_episode_steps

    def _observe(self) -> dict:
        qpos = self._robot_state.qpos14(self.env)[0].detach().cpu().numpy().astype(np.float32)
        obs = {
            "state": qpos[None, :],
            "step": np.asarray([self.steps], dtype=np.int64),
            "active": self.active.copy(),
        }
        for sensor_name, key in CAMERA_KEYS:
            rgb = self.env.scene[sensor_name].data.output["rgb"]
            if hasattr(rgb, "detach"):
                rgb = rgb.detach()
            if hasattr(rgb, "cpu"):
                rgb = rgb.cpu()
            arr = np.asarray(rgb, dtype=np.uint8)
            if arr.ndim == 3:
                arr = arr[None, ...]
            if arr.shape[0] != self.num_envs:
                raise RuntimeError(f"camera {sensor_name} returned batch {arr.shape[0]}, expected {self.num_envs}")
            obs[key] = arr
        return obs

    def observe(self) -> dict:
        if self.obs is None:
            self.obs = self._observe()
        else:
            # The server can change the active mask between a reset/step and observe() (e.g. a partition row that
            # just ended); the cached arrays stay valid, the control fields do not.
            self.obs["active"] = self.active.copy()
            self.obs["step"] = np.asarray([self.steps], dtype=np.int64)
        return {key: value.copy() if hasattr(value, "copy") else value for key, value in self.obs.items()}

    def _check_success(self) -> bool:
        success = self.env.cfg.success
        checks = dict(success.func(self.env, **success.params))
        return bool(checks.pop("success"))

    def _step_env(self, action: np.ndarray) -> None:
        tensor = self._torch.as_tensor(action, dtype=self._torch.float32, device=self.env.device).unsqueeze(0)
        self.env.step(tensor)

    def reset(self, rows: list, starts: list) -> None:
        if list(rows) != [0]:
            raise ValueError("the PiPER station backend serves only env row 0")
        start = starts[0] if starts else None
        if start is None:
            seed = random.SystemRandom().randrange(2 ** 31)
        elif isinstance(start, dict):
            seed = int(start.get("seed", start.get("id", 0)))
        else:
            seed = int(start)
        spec = self._EpisodeSpec(episode_id=f"station-{seed}", task=self.task_cls.task_name, seed=seed,
                                 variant=dict(self.variant), attempt=0)
        self._reset_episode(self.env, spec, "render")
        # InSpatio eval settles at the home pose before the policy starts.
        self._hold(self.env, self._robot_info.home_qpos, self.settle_s)
        self.steps = 0
        self.outcome = None
        self.last_action = None
        self.obs = self._observe()

    def step(self, actions: np.ndarray) -> np.ndarray:
        done = np.zeros(self.num_envs, dtype=bool)
        if not self.active[0] or self.outcome is not None:
            return done
        action = np.asarray(actions[0], dtype=np.float32).copy()
        self.last_action = action.copy()
        self._step_env(action)
        self.steps += 1
        if self.steps % self.success_check_steps == 0 and self._check_success():
            if self.settle_s > 0:
                self._hold(self.env, self.last_action, self.settle_s)
            final = self._check_success()
            self.outcome = {"success": bool(final), "term": "success" if final else "settled", "steps": int(self.steps)}
            done[0] = True
        elif self.steps >= self.max_episode_steps:
            self.outcome = {"success": False, "term": "timeout", "steps": int(self.steps)}
            done[0] = True
        self.obs = self._observe()
        return done

    def outcomes(self, done_rows: list) -> dict:
        out = {}
        for row in done_rows:
            if int(row) == 0 and self.outcome is not None:
                out[0] = self.outcome
                self.outcome = None
        return out

    def set_active(self, mask: np.ndarray) -> None:
        self.active = np.asarray(mask, dtype=bool).copy()

    def after_train_episodes(self, fresh_rows: list) -> None:
        if 0 in [int(row) for row in fresh_rows]:
            self.reset([0], [None])

    def info(self, live: bool) -> dict:
        return {
            "task": self.task,
            "text": self.text,
            "control_hz": self.control_hz,
            "max_steps": self.max_episode_steps,
            "labels": {},
            "joint_names": self._joint_names,
            "action_dim": self.action_dim,
            "interface": INTERFACE,
            "hold": "measured_joints",
            "joint_key": "state",
            "proprio": ["state"],
            "image_keys": [key for _, key in CAMERA_KEYS],
            "success_check_steps": self.success_check_steps,
            "kinematics": False,
        }

    def first_reset(self) -> None:
        self.active[:] = True
        self.reset([0], [0])
