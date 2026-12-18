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

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, "physicssmith")
DIST = os.path.join(ROOT, "dist")
MANIFEST = os.path.join(ADDON, "blender_manifest.toml")
BLENDER = bpy.app.binary_path
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def run(label, args):
    print(f"\n== {label}")
    proc = subprocess.run([BLENDER, "--background", "--factory-startup", *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    tail = [ln for ln in proc.stdout.splitlines() if ln.strip()][-6:]
    print("\n".join("   " + ln for ln in tail))
    if proc.returncode != 0:
        print(f"!! {label} failed (exit {proc.returncode})")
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


run("Tests", ["--python", os.path.join(ROOT, "tests", "run_tests.py")])
run("Panel check", ["--python", os.path.join(ROOT, "tests", "ui_smoke.py")])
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
