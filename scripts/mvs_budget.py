"""Bounded serial subprocess ledger for MVS-002; includes probes and failed jobs."""

import argparse, json, os, signal, subprocess, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "outputs/mvs-comparison"


def run(label, command):
    ledger = FOLDER / "budget.json"
    data = (
        json.loads(ledger.read_text())
        if ledger.exists()
        else dict(limit_seconds=10800, used_seconds=0, jobs=[])
    )
    if any(j["state"] == "running" for j in data["jobs"]):
        raise RuntimeError("Existing active or interrupted job requires inspection")
    if any(j["label"] == label for j in data["jobs"]):
        raise ValueError("Job label already used")
    remaining = data["limit_seconds"] - data["used_seconds"]
    if remaining <= 15:
        raise RuntimeError("Budget exhausted")
    duration = min(2685, remaining - 15)
    env = dict(
        os.environ, PYTHONPATH=str(ROOT), OMP_NUM_THREADS="4", OPENBLAS_NUM_THREADS="4"
    )
    site = ROOT / ".venv-mvs/lib/python3.10/site-packages"
    env["LD_LIBRARY_PATH"] = ":".join(
        [
            str(ROOT / ".venv-mvs/runtime/usr/lib/x86_64-linux-gnu"),
            str(site / "nvidia/cuda_runtime/lib"),
            str(site / "nvidia/curand/lib"),
            env.get("LD_LIBRARY_PATH", ""),
        ]
    )
    start = time.monotonic()
    job = dict(
        label=label,
        command=command,
        start_unix=time.time(),
        state="running",
        maximum_seconds=duration,
    )
    data["jobs"].append(job)

    def save():
        tmp = ledger.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2) + "\n")
        tmp.replace(ledger)

    save()
    with (FOLDER / (label + ".log")).open("w") as log:
        proc = subprocess.Popen(
            command,
            cwd=ROOT,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        job["pid"] = proc.pid
        save()
        reason = None
        try:
            while proc.poll() is None:
                elapsed = time.monotonic() - start
                if elapsed >= duration:
                    reason = "case or total budget bound"
                    break
                data["active_seconds"] = elapsed
                save()
                time.sleep(1)
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(timeout=5)
            seconds = time.monotonic() - start
            job.update(
                seconds=seconds,
                exit=proc.returncode,
                state="completed" if proc.returncode == 0 else "failed",
                stop=reason,
            )
            data["used_seconds"] += seconds
            data.pop("active_seconds", None)
            save()
    print(json.dumps(job), flush=True)
    return proc.returncode


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("label")
    p.add_argument("command", nargs=argparse.REMAINDER)
    a = p.parse_args()
    if not a.command:
        p.error("Command required")
    raise SystemExit(run(a.label, a.command))
