"""Verify a real handoff and reject semantic corruption, without GPU work.

Run after the fixed P0 full regression; leaves the supplied workspace unchanged.
"""

import argparse
import contextlib
import json
import shutil
import tempfile
from pathlib import Path
import numpy as np

from recon.workspace import Workspace, fingerprint, save, sha, validate_depth


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    a = parser.parse_args()
    source = a.workspace.resolve()
    validate_depth(source)
    results = {"valid_workspace": True, "rejected": []}
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "workspace"
        target.mkdir()
        dst = Workspace(target, dict(source=None, limit=48, steps=100))
        dst.import_for(source, ["tsdf"], "mesh")
        validate_depth(target)
        original = (target / "cameras.json").read_bytes()
        cameras = json.loads(original)
        for label, change in [
            ("held_out_split", lambda c: c[0].update(held_out=not c[0]["held_out"])),
            (
                "pose_translation_scale",
                lambda c: c[0]["T_camera_world_3x4"][0].__setitem__(
                    3, c[0]["T_camera_world_3x4"][0][3] + 1
                ),
            ),
            ("rectified_intrinsics", lambda c: c[0].update(f=c[0]["f"] * 2)),
            ("image_order", lambda c: c.reverse()),
        ]:
            c = json.loads(original)
            change(c)
            save(target / "cameras.json", c)
            try:
                validate_depth(target)
            except ValueError as e:
                results["rejected"].append(dict(case=label, error=str(e)))
            else:
                raise AssertionError(label)
            (target / "cameras.json").write_bytes(original)
        with np.load(target / "mvs.npz") as m:
            values = {k: m[k].copy() for k in m.files}
        saved = values["names"].copy()
        values["names"] = values["names"][::-1]
        np.savez_compressed(target / "mvs.npz", **values)
        try:
            validate_depth(target)
        except ValueError as e:
            results["rejected"].append(dict(case="depth_name_order", error=str(e)))
        else:
            raise AssertionError("depth_name_order")
        values["names"] = saved
        values["depth"][0, 0, 0] = -1
        np.savez_compressed(target / "mvs.npz", **values)
        try:
            validate_depth(target)
        except ValueError as e:
            results["rejected"].append(
                dict(case="invalid_negative_depth", error=str(e))
            )
        else:
            raise AssertionError("negative_depth")
    save(a.report, results)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
