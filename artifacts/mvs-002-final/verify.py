"""Verify actual model payloads after Git/LFS download. Python standard library only."""
import hashlib
import json
from pathlib import Path


def main():
    root = Path(__file__).resolve().parent
    manifest = json.loads((root / "manifest.json").read_text())
    errors = []
    for entry in manifest["files"]:
        path = root / entry["path"]
        if not path.is_file():
            errors.append(f"Missing: {entry['path']}; run python artifacts/mvs-002-final/restore.py")
            continue
        with path.open("rb") as source:
            prefix = source.read(128)
            source.seek(0)
            if prefix.startswith(b"version https://git-lfs.github.com/spec/v1"):
                errors.append(f"Placeholder instead of model: {entry['path']}; run restore.py")
                continue
            digest = hashlib.sha256()
            for block in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(block)
        if path.stat().st_size != entry["bytes"] or digest.hexdigest() != entry["sha256"]:
            errors.append(f"Size/hash mismatch: {entry['path']}")
        else:
            print(f"OK {entry['path']} ({entry['bytes']} bytes)")
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"Verified {len(manifest['files'])} actual payload files; SfM relative scale, mesh holes retained.")


if __name__ == "__main__":
    main()
