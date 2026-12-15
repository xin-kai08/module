"""Check interpreter isolation and run a small, synchronized GPU computation."""
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import torch


def main():
    report = {
        "python": sys.version,
        "executable": sys.executable,
        "prefix": sys.prefix,
        "base_prefix": sys.base_prefix,
        "isolated": sys.prefix != sys.base_prefix,
        "numpy": np.__version__,
        "torch": torch.__version__,
        "torch_cuda": torch.version.cuda,
        "cuda_available": torch.cuda.is_available(),
        "compiled_architectures": torch.cuda.get_arch_list(),
        "tools": {name: shutil.which(name) for name in ("colmap", "nvcc", "ffmpeg", "ns-train")},
    }
    try:
        x = torch.arange(4, device="cuda", dtype=torch.float32)
        result = (x * x).cpu().tolist()
        torch.cuda.synchronize()
        report.update(
            gpu=torch.cuda.get_device_name(0),
            compute_capability=torch.cuda.get_device_capability(0),
            gpu_result=result,
            gpu_test_passed=result == [0.0, 1.0, 4.0, 9.0],
        )
    except Exception as exc:
        report.update(gpu_test_passed=False, gpu_error=str(exc))
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    print(rendered)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(rendered + "\n", encoding="utf-8")
    return 0 if report["isolated"] and report["gpu_test_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
