"""CPU regressions for content validation and stage handoff dependency isolation."""

import copy
import tempfile
import unittest
from pathlib import Path
from recon.pipeline import parse_args
from recon.workspace import Workspace, save, safe, fingerprint


class ContractTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def workspace(self, name):
        p = self.root / name
        p.mkdir()
        return Workspace(p, dict(source=None, limit=12, steps=100))

    def stage(self, ws, name, files):
        for f in files:
            p = ws.root / f
            p.parent.mkdir(exist_ok=True, parents=True)
            p.write_text(name)
        ws.record(name, files, dict(name=name))

    def prepared(self, name="a"):
        ws = self.workspace(name)
        self.stage(ws, "prepare", ["frames.json", "images/a.jpg"])
        return ws

    def test_changed_bytes_rejected(self):
        ws = self.prepared()
        (ws.root / "images/a.jpg").write_text("changed")
        with self.assertRaisesRegex(ValueError, "Changed/missing"):
            ws.check("prepare")

    def test_empty_artifact_cannot_commit_stage(self):
        ws = self.workspace("empty")
        (ws.root / "empty.json").touch()
        with self.assertRaisesRegex(ValueError, "Changed/missing"):
            ws.record("prepare", ["empty.json"], {})
        self.assertNotIn("prepare", Workspace(ws.root).data["stages"])
        (ws.root / "empty.json").write_text("recovered")
        ws.record("prepare", ["empty.json"], {})
        self.assertIn("prepare", Workspace(ws.root).data["stages"])

    def test_extra_image_rejected(self):
        ws = self.prepared()
        (ws.root / "images/stranger.jpg").write_text("x")
        with self.assertRaisesRegex(ValueError, "inventory"):
            ws.check("prepare")

    def test_missing_dependency_rejected(self):
        ws = self.prepared()
        self.stage(ws, "sfm", ["registration.json"])
        del ws.data["stages"]["prepare"]
        with self.assertRaisesRegex(ValueError, "Missing upstream"):
            ws.check("sfm")

    def test_metadata_edit_rejected(self):
        ws = self.prepared()
        ws.data["stages"]["prepare"]["result"]["name"] = "fake"
        with self.assertRaisesRegex(ValueError, "metadata"):
            ws.check("prepare")

    def test_unit_change_rejected(self):
        ws = self.prepared()
        ws.data["conventions"]["world_units"] = "metres"
        ws.write()
        with self.assertRaisesRegex(ValueError, "convention"):
            Workspace(ws.root)

    def test_traversal_and_symlink_rejected(self):
        for n in ["../x", "/tmp/x", "a\\b"]:
            with self.assertRaisesRegex(ValueError, "Unsafe"):
                safe(self.root, n)
        (self.root / "link").symlink_to("/etc")
        with self.assertRaisesRegex(ValueError, "escapes"):
            safe(self.root, "link/passwd")

    def test_import_mvs_to_independent_branches(self):
        src = self.prepared()
        self.stage(src, "sfm", ["registration.json"])
        self.stage(src, "mvs", ["mvs.npz"])
        self.stage(src, "tsdf", ["mesh.npz"])
        self.stage(src, "train", ["params.pt"])
        for name, stages, kind in [
            ("mesh", ["tsdf", "export"], "mesh"),
            ("gs", ["train", "export"], "gaussians"),
        ]:
            dst = self.workspace(name)
            dst.import_for(src.root, stages, kind)
            self.assertEqual(set(dst.data["stages"]), {"prepare", "sfm", "mvs"})
            self.assertFalse((dst.root / "params.pt").exists())
            self.assertFalse((dst.root / "mesh.npz").exists())
            self.assertEqual(
                src.data["stages"]["mvs"]["signature"],
                dst.data["stages"]["mvs"]["signature"],
            )
            self.assertEqual(dst.check("mvs"), src.check("mvs"))

    def test_partial_argument_errors(self):
        with self.assertRaises(SystemExit):
            parse_args(["--output", "x", "--stages", "mvs", "sfm"])
        with self.assertRaises(SystemExit):
            parse_args(["--output", "x", "--sfm-model", "model"])
        self.assertEqual(
            parse_args(
                ["--output", "x", "--from-stage", "mvs", "--to-stage", "tsdf"]
            ).requested,
            ["mvs", "tsdf"],
        )


if __name__ == "__main__":
    unittest.main()
