"""Serialized conservative CUDA wall-time ledger with bounded termination."""

import argparse, json, os, signal, subprocess, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
out = ROOT / "outputs/mesh"
ledger = out / "budget.json"
parser = argparse.ArgumentParser()
parser.add_argument("--append", nargs="+")
a = parser.parse_args()
if ledger.exists():
    if not a.append:
        raise FileExistsError("Existing ledger")
    data = json.loads(ledger.read_text())
    if data["state"] != "finished":
        raise ValueError("Another suite is active")
else:
    data = dict(limit_seconds=10800, used_seconds=0, state="running", jobs=[])
jobs = a.append or ["R0", "R1", "R2"]
for case in jobs:
    if any(j["case"] == case for j in data["jobs"]) or (out / case).exists():
        raise FileExistsError("Case already exists: " + case)


def save():
    temp = ledger.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2) + "\n")
    temp.replace(ledger)


data["state"] = "running"
save()
for case in jobs:
    if data["used_seconds"] >= 10785:
        break
    cmd = [str(ROOT / ".venv-recon/bin/python"), "scripts/run_mesh_case.py", case]
    start = time.time()
    entry = dict(case=case, command=cmd, start_unix=start, state="running")
    data["jobs"].append(entry)
    save()
    with (out / (case + ".log")).open("w") as log:
        proc = subprocess.Popen(
            cmd,
            cwd=ROOT,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=dict(
                os.environ,
                PYTHONPATH=str(ROOT),
                OMP_NUM_THREADS="4",
                OPENBLAS_NUM_THREADS="4",
            ),
        )
        entry["pid"] = proc.pid
        reason = None
        while proc.poll() is None:
            elapsed = time.time() - start
            data["active_seconds"] = elapsed
            save()
            if elapsed >= 2685:
                reason = "45-minute case bound with termination reserve"
            if data["used_seconds"] + elapsed >= 10785:
                reason = "3-hour aggregate bound with termination reserve"
            if reason:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
                break
            time.sleep(3)
    entry.update(
        seconds=time.time() - start,
        exit=proc.returncode,
        state="completed" if proc.returncode == 0 else "failed",
        stop=reason,
    )
    data["used_seconds"] += entry["seconds"]
    data.pop("active_seconds", None)
    save()
    print(json.dumps(entry), flush=True)
    if case == "R0" and proc.returncode != 0:
        break
data["state"] = "finished"
save()
