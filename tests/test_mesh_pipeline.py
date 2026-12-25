import json, tempfile, unittest
from pathlib import Path
from recon.pipeline import parse_args, execute, effective_patch_radius
from recon.workspace import Workspace


class PatchSettingTest(unittest.TestCase):
    def test_resume_cannot_change_patch_before_mutation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ws = Workspace(
                root,
                dict(
                    source=None,
                    source_hashes=None,
                    limit=12,
                    steps=100,
                    mvs_patch_radius=8,
                ),
            )
            status = root / "status.json"
            status.write_text('{"state":"running"}')
            before = status.read_bytes()
            args = parse_args(
                [
                    "--output",
                    td,
                    "--resume",
                    "--stages",
                    "mvs",
                    "--mvs-patch-radius",
                    "4",
                ]
            )
            with self.assertRaisesRegex(ValueError, "original MVS patch"):
                execute(args)
            self.assertEqual(status.read_bytes(), before)

    def test_import_cannot_relabel_depth_setting(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "src"
            src.mkdir()
            ws = Workspace(src, dict(source=None, limit=12, steps=100))
            for stage, name in [
                ("prepare", "images/a.jpg"),
                ("sfm", "registration.json"),
                ("mvs", "mvs.npz"),
            ]:
                p = src / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(stage)
                ws.record(
                    stage,
                    [name],
                    {},
                    params=dict(patch_radius=8) if stage == "mvs" else {},
                )
            args = parse_args(
                [
                    "--output",
                    str(root / "dst"),
                    "--import-workspace",
                    str(src),
                    "--stages",
                    "train",
                    "--export-kind",
                    "gaussians",
                    "--mvs-patch-radius",
                    "4",
                ]
            )
            with self.assertRaisesRegex(
                ValueError, "Cannot relabel imported MVS patch"
            ):
                execute(args)
            self.assertEqual((src / "mvs.npz").read_text(), "mvs")

    def test_legacy_radius_defaults_to_four(self):
        with tempfile.TemporaryDirectory() as td:
            ws = Workspace(Path(td), dict(source=None, limit=12, steps=100))
            self.assertEqual(effective_patch_radius(ws), 4)

    def test_invalid_radius_rejected_by_cli(self):
        with self.assertRaises(SystemExit):
            parse_args(["--output", "unused", "--mvs-patch-radius", "3"])


if __name__ == "__main__":
    unittest.main()
