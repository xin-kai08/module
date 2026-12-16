"""Local reconstruction API. Run one worker behind the web application's private proxy."""

import json, os, shutil, subprocess, sys, uuid
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from fastapi import FastAPI, UploadFile, HTTPException, Request
from fastapi.responses import FileResponse
from recon.inputs import PHOTOS, VIDEOS, natural
from reconstruct import save

BASE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("RGB_JOBS", BASE / "outputs" / "jobs")).resolve()
MAX_BYTES = 2 * 1024**3
ALLOWED = {
    "viewer.html",
    "scene.ply",
    "mesh.ply",
    "scene.glb",
    "preview.jpg",
    "tour.mp4",
    "manifest.json",
    "metrics.json",
    "cameras.json",
    "mvs.npz",
}


def worker(job):
    out = job / "result"
    try:
        source = job / "input"
        video = next((f for f in source.iterdir() if f.suffix in VIDEOS), None)
        with (job / "pipeline.log").open("wb") as log:
            subprocess.run(
                [
                    sys.executable,
                    "-u",
                    str(BASE / "reconstruct.py"),
                    "--input",
                    str(video or source),
                    "--output",
                    str(out),
                ],
                cwd=BASE,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
                env=dict(os.environ, OMP_NUM_THREADS="4", OPENBLAS_NUM_THREADS="4"),
            )
    except Exception:
        path = out / "status.json"
        if not path.exists() or json.loads(path.read_text())["state"] != "failed":
            save(
                job / "failed.json",
                dict(
                    state="failed",
                    stage="worker",
                    error="Worker interrupted, see server log",
                ),
            )


@asynccontextmanager
async def lifespan(app):
    ROOT.mkdir(exist_ok=True, parents=True)
    with ThreadPoolExecutor(max_workers=1) as pool:
        app.state.pool = pool
        for job in ROOT.iterdir():
            if not (job / "queued.json").exists():
                continue
            if (job / "failed.json").exists():
                continue
            if not (job / "result").exists():
                pool.submit(worker, job)
            elif (
                not (job / "result/status.json").exists()
                or json.loads((job / "result/status.json").read_text())["state"]
                == "running"
            ):
                save(
                    job / "failed.json",
                    dict(state="failed", stage="interrupted", error="Server restarted"),
                )
        yield


app = FastAPI(title="RGB Reconstruction", lifespan=lifespan)


@app.middleware("http")
async def limit(request: Request, call_next):
    if request.method == "POST":
        size = request.headers.get("content-length", "")
        if not size.isdigit() or int(size) > MAX_BYTES:
            from fastapi.responses import JSONResponse

            return JSONResponse(
                {"detail": "Content-Length required, 2 GiB maximum"}, status_code=413
            )
    return await call_next(request)


@app.post("/jobs", status_code=202)
def create(files: list[UploadFile]):
    ext = [Path(f.filename or "").suffix.lower() for f in files]
    if not (
        (len(files) == 1 and ext[0] in VIDEOS)
        or (12 <= len(files) <= 600 and all(e in PHOTOS for e in ext))
    ):
        raise HTTPException(422, "Upload 12–600 photos or a single video")
    if shutil.disk_usage(ROOT).free < sum(f.size or 0 for f in files) + 1200 * 1024**2:
        raise HTTPException(507, "Insufficient storage")
    job = ROOT / uuid.uuid4().hex
    source = job / "input"
    source.mkdir(parents=True)
    for i, file in enumerate(sorted(files, key=lambda f: natural(Path(f.filename)))):
        with (source / f"{i:05d}{Path(file.filename).suffix.lower()}").open(
            "xb"
        ) as handle:
            shutil.copyfileobj(file.file, handle)
    result = dict(
        id=job.name, state="queued", percent=0, status_url="/jobs/" + job.name
    )
    save(job / "queued.json", result)
    app.state.pool.submit(worker, job)
    return result


def find(job_id):
    if (
        len(job_id) != 32
        or any(c not in "0123456789abcdef" for c in job_id)
        or not (ROOT / job_id / "queued.json").exists()
    ):
        raise HTTPException(404, "Unknown job")
    return ROOT / job_id


@app.get("/jobs/{job_id}")
def status(job_id: str):
    job = find(job_id)
    path = next(
        p
        for p in [job / "failed.json", job / "result/status.json", job / "queued.json"]
        if p.exists()
    )
    info = json.loads(path.read_text())
    info["id"] = job_id
    if info["state"] == "completed":
        info["artifacts"] = {
            f: f"/jobs/{job_id}/files/{f}"
            for f in sorted(ALLOWED)
            if (job / "result" / f).is_file()
        }
    return info


@app.get("/jobs/{job_id}/files/{name}")
def artifact(job_id: str, name: str):
    job = find(job_id)
    if name not in ALLOWED or name not in status(job_id).get("artifacts", {}):
        raise HTTPException(404)
    return FileResponse(
        job / "result" / name,
        media_type="model/gltf-binary" if name == "scene.glb" else None,
        headers={"X-Content-Type-Options": "nosniff"},
    )


@app.get("/", include_in_schema=False)
def integration_page():
    return FileResponse(BASE / "recon" / "upload.html")
