import argparse, json, os, signal, subprocess, time
from pathlib import Path

root = Path(__file__).resolve().parents[1]
out = root / "outputs/quality"
out.mkdir(exist_ok=True, parents=True)
parser = argparse.ArgumentParser()
parser.add_argument("--append-case", choices=["A600-fixed"])
args = parser.parse_args()
python = str(root / ".venv-recon/bin/python")
old = Path(
    os.environ.get(
        "QUALITY_BASELINE_ROOT", "/root/.codex/worktrees/staged-reconstruction/module"
    )
)
jobs = [
    ("A300", [python, "scripts/run_quality.py", "A300"]),
    ("A600", [python, "scripts/run_quality.py", "A600"]),
    ("A600-fixed", [python, "scripts/run_quality.py", "A600-fixed"]),
    ("C", [python, "scripts/run_quality.py", "C"]),
    (
        "B600",
        [
            python,
            "reconstruct.py",
            "--input",
            str(old / "data/prepared/47333462_vga_wide_all/images"),
            "--output",
            str(out / "B600"),
            "--limit",
            "600",
            "--steps",
            "10000",
            "--to-stage",
            "sfm",
        ],
    ),
    ("Bmatch", [python, "scripts/run_quality.py", "Bmatch"]),
]
ledger = out / "budget.json"
if ledger.exists() and not args.append_case:
    raise FileExistsError("Do not overwrite an existing experiment ledger")
if args.append_case:
    data = json.loads(ledger.read_text())
    if data["state"] != "finished":
        raise ValueError("Wait for the active GPU supervisor before appending")
    if (
        any(j["case"] == args.append_case for j in data["jobs"])
        or (out / args.append_case).exists()
    ):
        raise FileExistsError("Do not overwrite a previous case or its log")
    data["state"] = "running"
else:
    data = dict(limit_seconds=10800, used_seconds=0, jobs=[], state="running")


def save():
    temp = ledger.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2))
    temp.replace(ledger)


def run(label, cmd):
    # Reserve 15 seconds for poll interval and process-group termination.
    if data["used_seconds"] >= 10785:
        return False
    log = out / (label + ".log")
    start = time.time()
    record = dict(case=label, command=cmd, start_unix=start, state="running")
    data["jobs"].append(record)
    save()
    with log.open("w") as f:
        proc = subprocess.Popen(
            cmd,
            stdout=f,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            cwd=root,
            env=dict(
                os.environ,
                PYTHONPATH=str(root),
                OMP_NUM_THREADS="4",
                OPENBLAS_NUM_THREADS="4",
            ),
        )
        record["pid"] = proc.pid
        stop = None
        while proc.poll() is None:
            elapsed = time.time() - start
            data["active_seconds"] = elapsed
            save()
            if elapsed >= 2685:
                stop = "case 45-minute bound"
            if data["used_seconds"] + elapsed >= 10785:
                stop = "aggregate 3-hour bound"
            if stop:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
                break
            time.sleep(3)
    record.update(
        state="completed" if proc.returncode == 0 else "failed",
        exit=proc.returncode,
        seconds=time.time() - start,
        stop=stop,
    )
    data["used_seconds"] += record["seconds"]
    data.pop("active_seconds", None)
    save()
    print(json.dumps(record), flush=True)
    return proc.returncode == 0


if args.append_case:
    ok = run(args.append_case, [python, "scripts/run_quality.py", args.append_case])
    data["state"] = "finished"
    save()
    raise SystemExit(0 if ok else 1)
for label, cmd in jobs:
    if label in ("A600", "C") and not (out / "A300/experiment.json").exists():
        continue
    if label == "A600-fixed" and not (out / "A600/experiment.json").exists():
        continue
    if label == "Bmatch":
        p = out / "B600/registration.json"
        if not p.exists():
            continue
        stats = json.loads(p.read_text())
        if len(stats["components"]) == 1 and stats["registered"] == stats["images"]:
            continue
    run(label, cmd)
candidates = []
for name in ["B600", "B600-match"]:
    p = out / name / "registration.json"
    if p.exists():
        s = json.loads(p.read_text())
        candidates.append((s["registered"], -s["reprojection_px"], name))
if candidates:
    chosen = max(candidates)[2]
    data["B_selected"] = chosen
    save()
    run(
        "B-downstream",
        [
            python,
            "reconstruct.py",
            "--output",
            str(out / chosen),
            "--resume",
            "--from-stage",
            "mvs",
        ],
    )
data["state"] = "finished"
save()
print("GPU experiments finished", flush=True)
