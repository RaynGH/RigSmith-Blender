"""Test and package PhysicsSmith in one go.

    blender --background --factory-startup --python tools/build.py
    blender --background --factory-startup --python tools/build.py -- --bump patch   (or minor / major)

Runs the test suite and the panel check, optionally bumps the version in blender_manifest.toml,
clears Python caches, and builds dist/physicssmith-<version>.zip. Stops at the first failure.
"""
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, "physicssmith")
DIST = os.path.join(ROOT, "dist")
MANIFEST = os.path.join(ADDON, "blender_manifest.toml")
BLENDER = bpy.app.binary_path
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


PARTS = 4  # test runs at the same time


def run(jobs):
    """Blenders side by side: [(label, arguments)]. Stops the build if any fails."""
    procs = [(label, subprocess.Popen([BLENDER, "--background", "--factory-startup", "--python-exit-code", "1", *args],
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                      errors="replace")) for label, args in jobs]
    with ThreadPoolExecutor(len(procs)) as pool:
        said = list(pool.map(lambda job: job[1].communicate()[0], procs))
    failed = [label for label, proc in procs if proc.returncode != 0]
    for (label, proc), out in zip(procs, said):
        print(f"\n== {label}")
        print("\n".join("   " + ln for ln in [ln for ln in out.splitlines() if ln.strip()][-40 if proc.returncode else -4:]))
    if failed:
        print(f"!! Failed: {', '.join(failed)}")
        sys.exit(1)


def bump(kind):
    with open(MANIFEST, encoding="utf-8-sig") as f:  # -sig: tolerate a BOM, never write one
        text = f.read()
    major, minor, patch = map(int, re.search(r'^version = "(\d+)\.(\d+)\.(\d+)"', text, re.M).groups())
    major, minor, patch = {"major": (major + 1, 0, 0), "minor": (major, minor + 1, 0),
                           "patch": (major, minor, patch + 1)}[kind]
    new = f"{major}.{minor}.{patch}"
    text = re.sub(r'^version = "[^"]+"', f'version = "{new}"', text, count=1, flags=re.M)
    with open(MANIFEST, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(f"\n== Version bumped to {new}")


run([(f"Tests {i}/{PARTS}", ["--python", os.path.join(ROOT, "tests", "run_tests.py"), "--", f"{i}/{PARTS}"])
     for i in range(1, PARTS + 1)] + [("Panel check", ["--python", os.path.join(ROOT, "tests", "ui_smoke.py")])])
if "--bump" in argv:
    bump(argv[argv.index("--bump") + 1])
for dirpath, dirnames, _ in os.walk(ADDON):
    for d in dirnames:
        if d == "__pycache__":
            shutil.rmtree(os.path.join(dirpath, d))
os.makedirs(DIST, exist_ok=True)
for old in os.listdir(DIST):
    if old.endswith(".zip"):
        os.remove(os.path.join(DIST, old))
print("\n== Package")
proc = subprocess.run([BLENDER, "--factory-startup", "--command", "extension", "build",
                       "--source-dir", ADDON, "--output-dir", DIST], capture_output=True, text=True)
print("   " + (proc.stdout.strip().splitlines() or ["(no output)"])[-1])
sys.exit(proc.returncode)
