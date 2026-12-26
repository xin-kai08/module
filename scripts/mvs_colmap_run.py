"""Isolated CUDA backend; invoked only through the budget supervisor."""

import argparse, json, time
from pathlib import Path
import pycolmap as pc

p = argparse.ArgumentParser()
p.add_argument("workspace")
p.add_argument("--options", required=True)
a = p.parse_args()
root = Path(a.workspace)
cfg = json.loads(Path(a.options).read_text())
options = pc.PatchMatchOptions()
for k, v in cfg.items():
    if not hasattr(options, k):
        raise ValueError("Unknown option " + k)
    setattr(options, k, v)
assert pc.has_cuda
(root / "tool-runtime.json").write_text(
    json.dumps(
        dict(version=pc.__version__, has_cuda=pc.has_cuda, options=options.todict()),
        indent=2,
    )
    + "\n"
)
print("CUDA START", flush=True)
start = time.monotonic()
pc.patch_match_stereo(root, options=options)
(root / "completed.json").write_text(
    json.dumps(dict(seconds=time.monotonic() - start, version=pc.__version__), indent=2)
    + "\n"
)
print("CUDA COMPLETE", flush=True)
