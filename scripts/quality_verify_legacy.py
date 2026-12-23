"""Compare extracted filter to the trusted pre-refactor implementation on real data.

CPU, bounded first12 views. Reads the exact merged base source, not an invented
duplicate oracle, and requires nonzero retained pixels to avoid a trivial pass.
"""

import argparse, hashlib, json, subprocess
from pathlib import Path
import numpy as np, torch
import torch.nn.functional as F
from recon.stereo import geometric_consistency


def main():
    p = argparse.ArgumentParser()
    p.add_argument("candidates", type=Path)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    source = subprocess.check_output(
        ["git", "show", "15afd2b:recon/stereo.py"], text=True
    )
    start = source.index("    depth = []\n    for i in range(len(cams)):")
    end = source.index("    coverage = float", start)
    header = """def legacy(raw,T,f,rank):
    H,W=raw.shape[1:]
    cams=list(range(len(raw)))
    yy,xx=torch.meshgrid(torch.arange(H),torch.arange(W),indexing="ij")
    ray=torch.stack([(xx+.5-W/2)/f,(yy+.5-H/2)/f,torch.ones_like(xx)],-1)
    R=T[:,:,:3]
"""
    namespace = dict(
        torch=torch,
        F=F,
        gpu=lambda x: torch.as_tensor(np.asarray(x), dtype=torch.float32),
    )
    exec(
        header
        + source[start:end].replace('device="cuda"', 'device="cpu"')
        + "    return depth\n",
        namespace,
    )
    with np.load(a.candidates, allow_pickle=False) as d:
        n = min(12, len(d["raw_depth"]))
        raw = torch.from_numpy(d["raw_depth"][:n].copy())
        T = torch.from_numpy(d["T"][:n].copy())
        rank = torch.from_numpy(d["rank"][:n, :n].copy())
        f = float(d["f"])
    torch.set_num_threads(4)
    before = namespace["legacy"](raw, T, f, rank)
    after = geometric_consistency(raw, T, f, rank)
    assert before.count_nonzero() > 0, "trivial all-invalid comparison"
    assert torch.equal(before, after), "default geometry filter changed"
    a.output.write_text(
        json.dumps(
            dict(
                exact=True,
                views=n,
                width=raw.shape[2],
                height=raw.shape[1],
                retained=int(before.count_nonzero()),
                original_source_sha256=hashlib.sha256(source.encode()).hexdigest(),
                base_commit="15afd2b",
                device="CPU float32; only device literals adapted from original CUDA code",
            ),
            indent=2,
        )
    )
    print(a.output)


if __name__ == "__main__":
    main()
