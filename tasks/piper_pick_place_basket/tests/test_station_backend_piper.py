"""Engine-independent contract tests for the PiPER station backend.

The Isaac Sim/env/judge path is exercised on the simulator host; these tests run without a GPU and cover the transport
mapping: task facts, observation key/shape mapping, active-mask refresh, success/timeout outcomes and the example task
spec.  The backend module deliberately imports the simulator packages only inside __init__, so it can be imported here.
"""
from __future__ import annotations

import argparse
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "policy_development" / "station"))
sys.path.insert(0, str(ROOT / "tasks" / "piper_pick_place_basket"))

import numpy as np  # noqa: E402

from station_backend_piper import CAMERA_KEYS, INTERFACE, PiperStation  # noqa: E402


class _FakeTensor:
    def __init__(self, array):
        self.array = np.asarray(array)

    def __getitem__(self, index):
        return _FakeTensor(self.array[index])

    def detach(self):
        return self

    def cpu(self):
        return self

    def numpy(self):
        return self.array

    def astype(self, dtype):
        return self.array.astype(dtype)


class _FakeSensor:
    def __init__(self):
        self.data = type("Data", (), {"output": {"rgb": np.zeros((1, 4, 4, 3), dtype=np.uint8)}})()


class _FakeScene:
    def __getitem__(self, name):
        return _FakeSensor()


class _FakeEnv:
    scene = _FakeScene()


class TestPiperStationContract(unittest.TestCase):
    def make_backend(self):
        backend = PiperStation.__new__(PiperStation)
        backend.task = "piper_pick_place"
        backend.text = "Pick up the object and place it in the basket."
        backend.control_hz = 20.0
        backend.max_episode_steps = 1200
        backend.success_check_steps = 15
        backend._joint_names = [f"j{i}" for i in range(14)]
        return backend

    def test_info_and_interface(self):
        backend = self.make_backend()
        info = backend.info(live=False)
        self.assertEqual(info["interface"], INTERFACE)
        self.assertEqual(info["action_dim"], 14)
        self.assertEqual(info["hold"], "measured_joints")
        self.assertEqual(info["joint_key"], "state")
        self.assertEqual(info["image_keys"], [key for _, key in CAMERA_KEYS])
        self.assertEqual(info["success_check_steps"], 15)
        self.assertEqual(info["control_hz"], 20.0)
        self.assertEqual(info["max_steps"], 1200)
        self.assertFalse(info["kinematics"])
        self.assertEqual(backend.max_steps, 1200)

    def test_add_args_defaults(self):
        parser = argparse.ArgumentParser()
        PiperStation.add_args(parser)
        args = parser.parse_args([])
        self.assertEqual(args.piper_task, "piper_pick_place_public")
        self.assertEqual(args.piper_visual_mode, "clean")
        self.assertEqual(args.piper_max_steps, 0)
        self.assertEqual(args.piper_success_check_steps, 15)

    def test_observe_maps_arrays_and_refreshes_active(self):
        backend = self.make_backend()
        backend.env = _FakeEnv()
        backend.num_envs = 1
        backend.steps = 7
        backend.active = np.array([True])
        backend._robot_state = type("RobotState", (), {
            "qpos14": staticmethod(lambda env: _FakeTensor(np.arange(14, dtype=np.float32).reshape(1, 14)))
        })()
        obs = backend._observe()
        self.assertEqual(obs["state"].shape, (1, 14))
        self.assertEqual(obs["state"].dtype, np.float32)
        self.assertEqual(obs["cam_high"].shape, (1, 4, 4, 3))
        self.assertEqual(obs["cam_left_wrist"].shape, (1, 4, 4, 3))
        self.assertEqual(obs["cam_right_wrist"].shape, (1, 4, 4, 3))
        self.assertEqual(obs["step"].tolist(), [7])
        self.assertTrue(obs["active"][0])
        backend.obs = obs
        backend.active = np.array([False])
        backend.steps = 3
        out = backend.observe()
        self.assertFalse(out["active"][0])
        self.assertEqual(out["step"].tolist(), [3])

    def step_backend(self, success):
        backend = self.make_backend()
        backend.num_envs = 1
        backend.active = np.array([True])
        backend.outcome = None
        backend.steps = 0
        backend.max_episode_steps = 5
        backend.settle_s = 0.5
        backend.last_action = None
        backend.obs = None
        backend.env = object()
        backend._step_env = lambda action: None
        backend._hold = lambda env, action, seconds: None
        backend._check_success = lambda: success
        backend._observe = lambda: {}
        backend.success_check_steps = 1
        return backend

    def test_step_success_and_settle(self):
        backend = self.step_backend(success=True)
        done = backend.step(np.zeros((1, 14), dtype=np.float32))
        self.assertTrue(done[0])
        self.assertEqual(backend.outcome, {"success": True, "term": "success", "steps": 1})
        self.assertEqual(backend.outcomes([0]), {0: {"success": True, "term": "success", "steps": 1}})
        self.assertIsNone(backend.outcome)
        self.assertEqual(backend.outcomes([0]), {})

    def test_step_timeout(self):
        backend = self.step_backend(success=False)
        backend.steps = 4
        done = backend.step(np.zeros((1, 14), dtype=np.float32))
        self.assertTrue(done[0])
        self.assertEqual(backend.outcome["success"], False)
        self.assertEqual(backend.outcome["term"], "timeout")
        self.assertEqual(backend.outcome["steps"], 5)

    def test_inactive_step_is_ignored(self):
        backend = self.step_backend(success=False)
        backend.steps = 2
        backend.active = np.array([False])
        done = backend.step(np.zeros((1, 14), dtype=np.float32))
        self.assertFalse(done[0])
        self.assertEqual(backend.steps, 2)
        self.assertIsNone(backend.outcome)

    def test_success_check_cadence(self):
        backend = self.step_backend(success=True)
        backend.success_check_steps = 15
        done = backend.step(np.zeros((1, 14), dtype=np.float32))
        self.assertFalse(done[0])
        self.assertEqual(backend.steps, 1)
        self.assertIsNone(backend.outcome)
        backend.steps = 14
        done = backend.step(np.zeros((1, 14), dtype=np.float32))
        self.assertTrue(done[0])
        self.assertEqual(backend.outcome, {"success": True, "term": "success", "steps": 15})

    def test_task_spec_matches_backend(self):
        base = ROOT / "tasks" / "piper_pick_place_basket"
        spec = json.loads((base / "task.json").read_text())
        self.assertEqual(spec["schema"], "astra_station_task_v1")
        self.assertEqual(spec["policy_io"]["interface"], INTERFACE)
        self.assertEqual(spec["policy_io"]["image_keys"], [key for _, key in CAMERA_KEYS])
        self.assertEqual(spec["policy_io"]["action_dim"], 14)
        self.assertEqual(spec["station"]["runtime"], PiperStation.runtime)
        self.assertEqual(spec["station"]["num_envs"], 1)
        self.assertEqual(spec["station"]["partition_kind"], "piper_pick_place")
        self.assertTrue((base / spec["doc"]).is_file())
        self.assertTrue((base / spec["station_doc"]).is_file())
        self.assertEqual(spec["data"], "station:task_data/piper_pick_place_basket")


if __name__ == "__main__":
    unittest.main()
