"""Restore exact large model payloads from ordinary-Git gzip parts. No dependencies."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import tempfile


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def safe(root, name):
    path = root / name
    if Path(name).is_absolute() or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("Invalid package path")
    return path


def main():
    root = Path(__file__).resolve().parent
    manifest = json.loads((root / "manifest.json").read_text())
    for bundle in manifest["bundles"]:
        target = safe(root, bundle["output"])
        if target.exists():
            if target.stat().st_size != bundle["output_bytes"] or digest(target) != bundle["output_sha256"]:
                raise ValueError(f"Existing file differs; preserve it before restoring: {target.name}")
            print(f"Already verified: {target.name}")
            continue
        with tempfile.TemporaryDirectory(prefix=".restore-", dir=root) as td:
            temp = Path(td)
            archive = temp / "model.gz"
            combined = hashlib.sha256()
            total = 0
            with archive.open("wb") as output:
                for entry in bundle["parts"]:
                    part = safe(root, entry["path"])
                    if not part.is_file() or part.stat().st_size != entry["bytes"]:
                        raise ValueError(f"Missing/truncated archive part: {entry['path']}")
                    h = hashlib.sha256()
                    with part.open("rb") as source:
                        for block in iter(lambda: source.read(1024 * 1024), b""):
                            h.update(block)
                            combined.update(block)
                            output.write(block)
                            total += len(block)
                    if h.hexdigest() != entry["sha256"]:
                        raise ValueError(f"Archive part hash mismatch: {entry['path']}")
            if total != bundle["compressed_bytes"] or combined.hexdigest() != bundle["compressed_sha256"]:
                raise ValueError("Combined archive hash/size mismatch")
            payload = temp / "payload"
            h = hashlib.sha256()
            size = 0
            with gzip.open(archive, "rb") as source, payload.open("wb") as output:
                for block in iter(lambda: source.read(1024 * 1024), b""):
                    size += len(block)
                    if size > bundle["output_bytes"]:
                        raise ValueError("Decompressed model exceeds declared size")
                    h.update(block)
                    output.write(block)
            if size != bundle["output_bytes"] or h.hexdigest() != bundle["output_sha256"]:
                raise ValueError("Restored model hash/size mismatch")
            os.replace(payload, target)
        print(f"Restored exact original: {target.name} ({size} bytes)")
    from verify import main as verify
    verify()


if __name__ == "__main__":
    main()
