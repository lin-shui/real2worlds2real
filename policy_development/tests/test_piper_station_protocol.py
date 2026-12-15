"""End-to-end test of the PiPER branch protocol carried by the trunk station transport.

The branch contract is InSpatio's: interface `piper_dual_qpos_20hz_h30`, measured state under `state` (14-D qpos),
cameras `cam_high`, `cam_left_wrist`, `cam_right_wrist`, and 14-D absolute joint targets at 20 Hz.  A synthetic backend
exercises the station protocol, the recording runner and the evaluation artifacts without a simulator or GPU.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PD = HERE.parent
CLIENT = PD / "station" / "client"
SERVER = PD / "station" / "server"
RUNTIME = PD / "runtime"

BACKEND = '''\
import numpy as np


class PiperFake:
    partition_kind = "piper_fake"
    runtime = "python"

    @classmethod
    def add_args(cls, parser):
        pass

    def __init__(self, args, num_envs):
        self.N = int(num_envs)
        self.num_envs = self.N
        self.task = "piper_fake"
        self.steps = np.zeros(self.N, np.int64)
        self.state = np.zeros((self.N, 14), np.float64)
        self.active = np.ones(self.N, bool)

    def info(self, live):
        return {"task": "piper_fake", "text": "pick the object and put it in the basket",
                "control_hz": 20, "max_steps": 30, "labels": {},
                "action_dim": 14, "interface": "piper_dual_qpos_20hz_h30", "hold": "measured_joints",
                "joint_key": "state", "kinematics": False, "proprio": ["state"],
                "image_keys": ["cam_high", "cam_left_wrist", "cam_right_wrist"]}

    @property
    def action_dim(self):
        return 14

    @property
    def max_steps(self):
        return 30

    def set_active(self, mask):
        self.active = np.asarray(mask, bool).copy()

    def reset(self, rows, starts):
        for r in rows:
            self.steps[r] = 0
            self.state[r] = 0.0

    def validate_actions(self, actions):
        if actions.shape != (self.N, 14) or not np.isfinite(actions).all():
            return f"actions must be finite, shape ({self.N}, 14)"
        return None

    def step(self, actions):
        done = np.zeros(self.N, bool)
        for r in range(self.N):
            if not self.active[r]:
                continue
            self.steps[r] += 1
            self.state[r] = np.asarray(actions[r], np.float64)
            done[r] = self.steps[r] >= 22
        return done

    def outcomes(self, done_rows):
        return {r: {"success": True, "term": "success", "steps": int(self.steps[r])} for r in done_rows}

    def after_train_episodes(self, fresh_rows):
        for r in fresh_rows:
            self.steps[r] = 0
            self.state[r] = 0.0

    def observe(self):
        cameras = {}
        for i, key in enumerate(("cam_high", "cam_left_wrist", "cam_right_wrist")):
            img = np.zeros((self.N, 6, 8, 3), np.uint8)
            for r in range(self.N):
                img[r, :, :, 0] = (7 * int(self.steps[r]) + 11 * r + i) % 255
                img[r, :, :, 1] = 64 + 32 * i
            cameras[key] = img
        return {**cameras, "state": self.state.astype(np.float32),
                "step": self.steps.astype(np.int64), "active": self.active.copy()}

    def first_reset(self):
        pass
'''

POLICY = '''\
import numpy as np


class Policy:
    def __init__(self, info):
        self.info = info

    def reset(self, env):
        pass

    def act(self, obs):
        return np.full((len(obs["state"]), 14), 2.0, np.float32)
'''


class PiperStationProtocolTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "backend.py").write_text(BACKEND)
        self.policy = self.root / "policy.py"
        self.policy.write_text(POLICY)
        ids = {"dev": [51, 52], "unseen": [66, 67], "heldout": [1]}
        sealed = {"ids": ids, "starts": {k: {str(i): i for i in v} for k, v in ids.items()}}
        (self.root / "sealed.json").write_text(json.dumps(sealed))
        (self.root / "token").write_text("test-token")
        self.sock = self.root / "station.sock"
        env = os.environ.copy()
        env["PYTHONPATH"] = os.pathsep.join([str(CLIENT), str(RUNTIME)])
        self.env = env
        self.log = open(self.root / "server.log", "w")
        self.srv = subprocess.Popen(
            [sys.executable, "-u", str(SERVER / "serve.py"), "--backend", f"{self.root / 'backend.py'}:PiperFake",
             "--runtime", "python", "--task", "piper_fake", "--num_envs", "2", "--socket", str(self.sock),
             "--run", str(self.root / "run"), "--sealed", str(self.root / "sealed.json"),
             "--token", str(self.root / "token")],
            stdout=self.log, stderr=subprocess.STDOUT, env=env)
        self.addCleanup(self._stop_server)
        deadline = time.time() + 30
        while time.time() < deadline and not self.sock.exists():
            if self.srv.poll() is not None:
                break
            time.sleep(0.05)
        if not self.sock.exists():
            self.log.flush()
            self.fail(f"station did not start: {(self.root / 'server.log').read_text()}")

    def _stop_server(self):
        if self.srv.poll() is None:
            self.srv.terminate()
            try:
                self.srv.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.srv.kill()
        self.log.close()

    def run_script(self, script, *args):
        p = subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True, timeout=180,
                           env={**self.env, "STATION_SOCKET": str(self.sock)})
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return p

    def test_rollout_records_branch_observations_and_14_joint_targets(self):
        rec, out = self.root / "rec", self.root / "rollout.json"
        self.run_script(RUNTIME / "rollout_runner.py", str(self.policy), str(out), "--record", str(rec),
                        "--episodes", "2")
        res = json.loads(out.read_text())
        self.assertEqual((res["n"], res["success"], res["recorded"]), (2, 2, 2))
        files = sorted(rec.glob("ep_*.npz"))
        self.assertEqual(len(files), 2)
        with np.load(files[0]) as z:
            for key in ("cam_high", "cam_left_wrist", "cam_right_wrist", "state", "target"):
                self.assertIn(key, z.files)
            self.assertNotIn("action", z.files)
            self.assertEqual(z["cam_high"].shape, (22, 6, 8, 3))
            self.assertEqual(z["cam_left_wrist"].dtype, np.uint8)
            self.assertEqual(z["state"].shape, (22, 14))
            self.assertEqual(z["target"].shape, (22, 14))
            np.testing.assert_allclose(z["target"][0], 2.0)

    def test_eval_artifacts_include_branch_cameras_and_targets(self):
        out, art = self.root / "eval.json", self.root / "art"
        self.run_script(CLIENT / "eval_runner.py", str(self.policy), "dev", "51,52", str(out), "--artifacts", str(art))
        res = json.loads(out.read_text())
        self.assertEqual((res["n"], res["success"]), (2, 2))
        for rid in (51, 52):
            d = art / str(rid)
            self.assertTrue((d / "outcome.json").is_file())
            with np.load(d / "media" / "keyframes.npz") as z:
                self.assertEqual(sorted(z.files), ["cam_high", "cam_left_wrist", "cam_right_wrist", "step"])
                self.assertEqual(z["cam_high"].shape, (2, 6, 8, 3))
                self.assertEqual(z["step"].tolist(), [0, 20])
            rows = [json.loads(line) for line in (d / "episode" / "steps.jsonl").read_text().splitlines()]
            self.assertEqual(len(rows), 22)
            self.assertEqual(rows[0]["step"], 0)
            self.assertEqual(len(rows[0]["state"]), 14)
            self.assertEqual(len(rows[0]["target"]), 14)
        sys.path.insert(0, str(RUNTIME))
        import diagnostics

        rows = [{"id": 51, "success": True, "term": "success", "steps": 22},
                {"id": 52, "success": True, "term": "success", "steps": 22}]
        rows = diagnostics.from_artifacts(art, {}, rows)
        self.assertEqual(rows[0]["diag"]["objects"], {})
        self.assertEqual(rows[0]["diag"]["steps"], 22)

    def test_hold_action_uses_the_branch_state_key(self):
        sys.path.insert(0, str(CLIENT))
        from program_runtime import hold_action, hold_rule, joint_key

        info = {"action_dim": 14, "hold": "measured_joints", "joint_key": "state"}
        obs = {"state": np.arange(28, dtype=np.float32).reshape(2, 14), "step": np.zeros(2, np.int64),
               "active": np.ones(2, bool)}
        self.assertEqual(joint_key(info, obs), "state")
        np.testing.assert_array_equal(hold_action(info, obs), obs["state"])
        legacy = {"action_dim": 29, "hold": "measured_joints"}
        obs29 = {"q29": np.ones((2, 29), np.float32)}
        self.assertEqual(joint_key(legacy, obs29), "q29")
        np.testing.assert_array_equal(hold_action(legacy, obs29), obs29["q29"])
        self.assertEqual(hold_rule(legacy), "measured_joints")
        with self.assertRaises(ValueError):
            hold_action({"action_dim": 14, "hold": "measured_joints"}, {"step": np.zeros(2)})


if __name__ == "__main__":
    unittest.main()
