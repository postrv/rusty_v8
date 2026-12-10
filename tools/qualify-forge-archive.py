"""Check the producing Actions run, ZIP and per-file SHA-256 before testing."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import urllib.request
import zipfile


def metadata(path):
    repo = os.environ["GITHUB_REPOSITORY"]
    return json.loads(subprocess.check_output(["gh", "api", f"repos/{repo}/actions/{path}"]))


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


class ArtifactRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        redirected = super().redirect_request(*args, **kwargs)
        if redirected is not None:
            redirected.remove_header("Authorization")
        return redirected


target = os.environ["TARGET"]
run = os.environ["BUILD_RUN"]
source = os.environ["BUILD_REVISION"]
name = f"v8-simdutf-{target}"
deadline = time.monotonic() + 100 * 60
while True:
    state = metadata(f"runs/{run}")
    assert state["head_sha"] == source
    records = metadata(f"runs/{run}/artifacts?per_page=100")["artifacts"]
    matches = [item for item in records if item["name"] == name]
    if matches:
        assert len(matches) == 1
        artifact = matches[0]
        break
    if state["status"] == "completed" or time.monotonic() >= deadline:
        raise SystemExit(f"Missing native artifact {name} from {source}")
    print(f"Waiting for build {run} to upload {name}", flush=True)
    time.sleep(30)

assert artifact["workflow_run"]["head_sha"] == source and not artifact["expired"]
jobs = metadata(f"runs/{run}/jobs?per_page=100")["jobs"]
build_job, = [job for job in jobs if job["name"] == target]
assert any(step["name"] == "Build native archive and bindings" and step["conclusion"] == "success"
           for step in build_job["steps"])
dest = Path(os.environ["RUNNER_TEMP"]) / "forge-native"
dest.mkdir(exist_ok=True)
archive = dest / "candidate.zip"
request = urllib.request.Request(artifact["archive_download_url"], headers={
    "Authorization": "Bearer " + os.environ["GH_TOKEN"],
    "Accept": "application/vnd.github+json",
})
opener = urllib.request.build_opener(ArtifactRedirect())
with opener.open(request, timeout=120) as response, archive.open("wb") as output:
    shutil.copyfileobj(response, output)
zip_digest = digest(archive)
assert "sha256:" + zip_digest == artifact["digest"]

lib = (f"rusty_v8_release_{target}.lib.gz" if "windows" in target
       else f"librusty_v8_release_{target}.a.gz")
binding = f"src_binding_release_{target}.rs"
expected = {lib, binding, f"native-dependencies-{target}.txt"}
with zipfile.ZipFile(archive) as source_zip:
    assert sorted(source_zip.namelist()) == sorted(expected | {"SHA256SUMS"})
    for path in source_zip.namelist():
        with source_zip.open(path) as source_file, (dest / path).open("wb") as output:
            shutil.copyfileobj(source_file, output)
hashes = {}
for line in (dest / "SHA256SUMS").read_text().splitlines():
    match = re.fullmatch(r"([a-f0-9]{64})  (.+)", line)
    assert match, line
    file_hash, path = match.groups()
    assert path in expected and path not in hashes and digest(dest / path) == file_hash
    hashes[path] = file_hash
assert set(hashes) == expected
with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as environment:
    print(f"RUSTY_V8_ARCHIVE={dest / lib}", file=environment)
    print(f"RUSTY_V8_ARCHIVE_SHA256={hashes[lib]}", file=environment)
    print(f"RUSTY_V8_SRC_BINDING_PATH={dest / binding}", file=environment)
report = {"release_source": source, "test_source": os.environ["GITHUB_SHA"],
          "run": run, "target": target, "artifact_id": artifact["id"],
          "zip_sha256": zip_digest, "files": hashes}
print(json.dumps(report, indent=2))
with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
    print("Verified archive provenance\n\n```json\n" + json.dumps(report, indent=2) + "\n```", file=summary)
