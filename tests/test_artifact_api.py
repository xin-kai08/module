"""Partial CLI jobs must not be published as complete upload jobs."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import server
from recon.workspace import save


class ArtifactAPITest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.patch = patch.object(server, "ROOT", self.root)
        self.patch.start()
        self.id = "a" * 32
        self.job = self.root / self.id
        self.result = self.job / "result"
        self.result.mkdir(parents=True)
        save(self.job / "queued.json", dict(state="queued"))
        (self.result / "scene.glb").write_bytes(b"test-artifact-routing")
        (self.result / "params.pt").write_bytes(b"private")
        self.client = TestClient(server.app)

    def tearDown(self):
        self.client.close()
        self.patch.stop()
        self.tmp.cleanup()

    def test_manifest_public_set_matches_server(self):
        from recon.workspace import PUBLIC_FILES

        self.assertEqual(set(PUBLIC_FILES) | {"manifest.json"}, server.ALLOWED)
        self.assertNotIn("params.pt", PUBLIC_FILES)

    def test_partial_stage_cannot_download(self):
        save(self.result / "status.json", dict(state="stages_completed"))
        response = self.client.get(f"/jobs/{self.id}").json()
        self.assertNotIn("artifacts", response)
        self.assertEqual(
            self.client.get(f"/jobs/{self.id}/files/scene.glb").status_code, 404
        )

    def test_complete_retains_download_whitelist(self):
        save(self.result / "status.json", dict(state="completed"))
        response = self.client.get(f"/jobs/{self.id}").json()
        self.assertIn("scene.glb", response["artifacts"])
        self.assertEqual(
            self.client.get(response["artifacts"]["scene.glb"]).status_code, 200
        )
        self.assertEqual(
            self.client.get(f"/jobs/{self.id}/files/params.pt").status_code, 404
        )


if __name__ == "__main__":
    unittest.main()
