#!/usr/bin/env python3
"""Compile the changed C++ bridge before the full archive during native CI."""
import os
from pathlib import Path
import shutil
import subprocess
import sys


args = sys.argv[1:]
out = Path(args[args.index("-C") + 1])
binary = out.parent / "ninja_gn_binaries" / "ninja" / ("ninja.exe" if os.name == "nt" else "ninja")
ninja = str(binary) if binary.exists() else shutil.which("ninja")
if not ninja:
    raise SystemExit("The GN build needs a Ninja executable")

if args[-1] == "rusty_v8" and "-t" not in args:
    targets = subprocess.check_output([ninja, "-C", str(out), "-t", "targets", "all"], text=True)
    outputs = (line.split(": ", 1)[0] for line in targets.splitlines())
    objects = [name for name in outputs if "rusty_v8" in name and name.endswith(
        ("/binding.o", ".binding.o", "/binding.obj", ".binding.obj"))]
    if len(objects) == 1:
        print(f"Checking {objects[0]} with the configured native compiler", flush=True)
        subprocess.run([ninja, *args[:-1], objects[0]], check=True)
    else:
        print("Checking binding.cc as part of the full build", flush=True)

sys.exit(subprocess.call([ninja, *args]))
