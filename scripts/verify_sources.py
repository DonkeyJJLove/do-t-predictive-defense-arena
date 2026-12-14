"""Verify byte-identical vendored source pins without network access."""
import hashlib
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
manifest = json.loads((root / "docs/SOURCE_PROVENANCE.json").read_text())
checked = []
for entry in manifest["files"]:
    raw = (root / entry["local_path"]).read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    if sha != entry["source_sha256"] or blob != entry["original_blob_sha1"]:
        raise SystemExit("Pinned source differs: " + entry["local_path"])
    checked.append(entry["local_path"])
print(json.dumps({"status": "PASS", "byte_identical_files": checked}))
