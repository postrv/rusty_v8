"""Capture upstream notice files and the archive's GN dependency graph."""
import gzip
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile


def source_notices():
    listing = subprocess.check_output(["git", "ls-files", "--recurse-submodules", "-z"])
    paths = (Path(entry.decode()) for entry in listing.split(b"\0") if entry)
    prefixes = ("license", "licence", "copying", "copyright", "notice", "authors")
    with open("engine-source-notices.tar.gz", "wb") as target:
        with gzip.GzipFile(filename="", fileobj=target, mode="wb", mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w") as archive:
                for path in sorted(paths):
                    if not path.name.lower().startswith(prefixes) or not path.is_file():
                        continue
                    data = path.read_bytes()
                    info = tarfile.TarInfo(path.as_posix())
                    info.size = len(data)
                    archive.addfile(info, io.BytesIO(data))


def native_dependencies(project):
    targets = json.loads(Path(project).read_text(encoding="utf-8"))["targets"]
    pending = ["//:rusty_v8"]
    visited = set()
    while pending:
        label = pending.pop()
        if label in visited:
            continue
        visited.add(label)
        pending.extend(targets[label].get("deps", []))
    print("\n".join(sorted(visited)))


if __name__ == "__main__":
    if len(sys.argv) == 1:
        source_notices()
    else:
        native_dependencies(sys.argv[1])
