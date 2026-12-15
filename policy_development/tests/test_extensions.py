"""Tests for the trunk extension seams: open manifest families, interface globs, extra tool directories, extension
manifests, pinned external files and receipt format/metadata passthrough."""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
PD = HERE.parent
sys.path.insert(0, str(PD / "src"))

from astra_station import catalog  # noqa: E402
from astra_station.campaign import Campaign  # noqa: E402


def tool_manifest(tool_id="base_tool", family="custom_family", interfaces=("piper_*",), **extra):
    manifest = {
        "schema": "astra_station_tool_v1",
        "id": tool_id,
        "family": family,
        "description": "Test tool for the trunk extension seams.",
        "arguments": {"type": "object", "properties": {}},
        "adapter": {"argv": ["python3", "adapter.py"], "timeout_seconds": 600},
        "status": "ready",
    }
    if interfaces is not None:
        manifest["interfaces"] = list(interfaces)
    manifest.update(extra)
    return manifest


def extension_manifest(ext_id="example_branch", tools=("tools",), **extra):
    manifest = {
        "schema": "astra_station_extension_v1",
        "id": ext_id,
        "version": "0.1.0",
        "description": "Test extension manifest.",
        "tools": list(tools),
    }
    manifest.update(extra)
    return manifest


class ExtensionSeamTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.tools = self.root / "tools"
        self.tools.mkdir(parents=True)
        self.site_cfg = {"worker_python": sys.executable, "station_root": str(self.root / "station")}

    def put(self, directory, name, manifest):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / name).write_text(json.dumps(manifest))
        return directory / name

    def test_wildcard_interfaces_and_open_family(self):
        self.put(self.tools, "base.json", tool_manifest())
        self.put(self.tools, "all.json", tool_manifest(tool_id="all_tool", family="analysis", interfaces=None))
        tools = catalog.load(self.tools, self.root, self.site_cfg)
        base = tools["base_tool"]["manifest"]
        self.assertEqual(base["family"], "custom_family")
        self.assertTrue(catalog.applies(base, "piper_dual_qpos_20hz_h30"))
        self.assertFalse(catalog.applies(base, "cloud_q29"))
        self.assertFalse(catalog.applies(base, None))
        self.assertTrue(catalog.applies(tools["all_tool"]["manifest"], None))
        menu = {row["tool"]: row for row in catalog.menu(tools)}
        self.assertEqual(menu["base_tool"]["family"], "custom_family")

    def test_extra_tool_dirs_and_list_input(self):
        self.put(self.tools, "base.json", tool_manifest())
        extra = self.root / "more_tools"
        self.put(extra, "extra.json", tool_manifest(tool_id="extra_tool", interfaces=["piper_dual_qpos_20hz_h30"]))
        cfg = {**self.site_cfg, "extra_tools_dirs": ["more_tools"]}
        tools = catalog.load(self.tools, self.root, cfg)
        self.assertEqual(set(tools), {"base_tool", "extra_tool"})
        self.assertIn("extra_tool", catalog.load([self.tools, extra], self.root, self.site_cfg))
        self.put(extra, "duplicate.json", tool_manifest(tool_id="base_tool"))
        with self.assertRaises(ValueError):
            catalog.load([self.tools, extra], self.root, self.site_cfg)

    def test_extension_manifest_adds_tool_directory(self):
        self.put(self.tools, "base.json", tool_manifest())
        ext_dir = self.root / "extensions"
        self.put(ext_dir, "branch.json", extension_manifest())
        self.put(ext_dir / "tools", "branch.json",
                 tool_manifest(tool_id="branch_tool", family="serving", interfaces=["piper_dual_qpos_20hz_h30"]))
        cfg = {**self.site_cfg, "extension_dirs": ["extensions"]}
        tools = catalog.load(self.tools, self.root, cfg)
        self.assertEqual(set(tools), {"base_tool", "branch_tool"})
        self.assertEqual(tools["branch_tool"]["manifest"]["family"], "serving")
        self.assertTrue(catalog.applies(tools["branch_tool"]["manifest"], "piper_dual_qpos_20hz_h30"))

    def test_invalid_extension_manifest_is_rejected(self):
        self.put(self.tools, "base.json", tool_manifest())
        bad = self.root / "bad_extensions"
        self.put(bad, "bad.json", {"schema": "astra_station_extension_v1", "id": "bad", "description": "missing version"})
        with self.assertRaises(ValueError):
            catalog.load(self.tools, self.root, {**self.site_cfg, "extension_dirs": ["bad_extensions"]})
        self.put(bad, "bad.json", extension_manifest(tools=("missing_tools",)))
        with self.assertRaises(ValueError):
            catalog.load(self.tools, self.root, {**self.site_cfg, "extension_dirs": ["bad_extensions"]})

    def test_pin_files_are_hashed_and_missing_ones_disable_the_tool(self):
        engine = self.root / "engine.py"
        engine.write_text("v1")
        self.put(self.tools, "pinned.json", tool_manifest(tool_id="pinned_tool", pin_files=["{repo}/engine.py"]))
        tools = catalog.load(self.tools, self.root, self.site_cfg)
        inputs = tools["pinned_tool"]["inputs"]
        self.assertTrue(any(Path(k).resolve() == engine.resolve() for k in inputs))
        before = catalog.pins(tools)
        engine.write_text("v2")
        after = catalog.pins(catalog.load(self.tools, self.root, self.site_cfg))
        self.assertNotEqual(before, after)
        self.put(self.tools, "missing.json", tool_manifest(tool_id="missing_tool", pin_files=["{repo}/missing.py"]))
        tools = catalog.load(self.tools, self.root, self.site_cfg)
        self.assertEqual(tools["missing_tool"]["manifest"]["status"], "unavailable")
        self.assertIn("missing.py", tools["missing_tool"]["manifest"]["status_note"])

    def test_receipt_format_and_metadata_are_preserved_and_resolved(self):
        ws = self.root / "ws"
        cand = ws / "candidates" / "c1"
        cand.mkdir(parents=True)
        (cand / "policy.py").write_text("class Policy:\n    pass\n")
        dataset = ws / "datasets" / "d1"
        dataset.mkdir(parents=True)
        (dataset / "meta.txt").write_text("episode")
        fake = types.SimpleNamespace(ws=ws.resolve(), s={"candidates": {}, "datasets": {}})
        created = {
            "candidates": [{"name": "c1", "kind": "policy", "path": str(cand), "note": "test candidate",
                            "entry": "policy.py", "format": "starvla_package",
                            "metadata": {"recipe": "piper_dual_qpos_20hz_h30"}, "params": {"x": 1}}],
            "datasets": [{"name": "d1", "path": str(dataset), "episodes": 3, "note": "test dataset",
                          "format": "lerobot_v2.1", "metadata": {"episodes": 3, "fps": 20}}],
        }
        out = Campaign._register(fake, created, "train_starvla", {}, "job1")
        self.assertEqual(out["candidates"], ["c1"])
        self.assertEqual(out["datasets"], ["d1"])
        self.assertEqual(fake.s["candidates"]["c1"]["format"], "starvla_package")
        self.assertEqual(fake.s["candidates"]["c1"]["metadata"], {"recipe": "piper_dual_qpos_20hz_h30"})
        self.assertEqual(fake.s["datasets"]["d1"]["format"], "lerobot_v2.1")
        self.assertEqual(fake.s["datasets"]["d1"]["metadata"], {"episodes": 3, "fps": 20})
        resolved = Campaign._resolve(fake, {"candidate": "c1", "datasets": [{"name": "d1"}]})
        self.assertEqual(resolved["candidates"]["c1"]["format"], "starvla_package")
        self.assertEqual(resolved["candidates"]["c1"]["metadata"], {"recipe": "piper_dual_qpos_20hz_h30"})
        self.assertEqual(Path(resolved["candidates"]["c1"]["path"]).resolve(), cand.resolve())
        self.assertEqual(resolved["datasets"]["d1"]["format"], "lerobot_v2.1")
        self.assertEqual(resolved["datasets"]["d1"]["metadata"], {"episodes": 3, "fps": 20})
        self.assertEqual(Path(resolved["datasets"]["d1"]["path"]).resolve(), dataset.resolve())

    def test_templates_are_valid_manifests(self):
        from astra_station.common import validate
        from astra_station.extensions import EXTENSION_SCHEMA

        validate(json.loads((PD / "templates" / "extension.example.json").read_text()), EXTENSION_SCHEMA)
        validate(json.loads((PD / "templates" / "tool.example.json").read_text()), catalog.TOOL_SCHEMA)


if __name__ == "__main__":
    unittest.main()
