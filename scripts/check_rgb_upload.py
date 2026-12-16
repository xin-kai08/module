"""Exercise multipart upload and polling using a video made from local RGB photos."""

import sys, time, cv2
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
import server
from tempfile import TemporaryDirectory

with TemporaryDirectory() as d:
    clip = Path(d) / "input.mp4"
    writer = cv2.VideoWriter(str(clip), cv2.VideoWriter_fourcc(*"mp4v"), 3, (776, 520))
    for p in sorted(Path("data/room/images").glob("*.JPG"))[208:256]:
        writer.write(cv2.resize(cv2.imread(str(p)), (776, 520)))
    writer.release()
    with TestClient(server.app) as c:
        assert c.post("/jobs", files={"files": ("bad.txt", b"bad")}).status_code == 422
        result = c.post(
            "/jobs", files={"files": ("test.mp4", clip.read_bytes(), "video/mp4")}
        )
        assert result.status_code == 202, result.text
        url = result.json()["status_url"]
        print(url, flush=True)
        for _ in range(600):
            r = c.get(url).json()
            if r["state"] in ["failed", "completed"]:
                break
            time.sleep(1)
        print(r, flush=True)
        assert r["state"] == "completed"
        for path in r["artifacts"].values():
            res = c.get(path)
            assert res.status_code == 200 and len(res.content) > 0
        assert c.get(url + "/files/params.pt").status_code == 404
