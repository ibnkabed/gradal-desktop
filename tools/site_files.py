"""Puts the four downloads on the page, cut into parts that site/_worker.js joins again.

    python tools/site_files.py <folder with the release files>      ->  site/_dl/<win|mac|android|iphone>/

Run it with the very files of the Release, then deploy the page.
"""
import hashlib
import json
import shutil
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parents[1] / "site" / "_dl"
PART = 20 << 20
FILES = {"win": ("Gradal-Desktop.exe", "application/vnd.microsoft.portable-executable"), "mac": ("Gradal-Desktop-Mac.dmg", "application/x-apple-diskimage"),
         "android": ("Gradal-Scan-Android.apk", "application/vnd.android.package-archive"), "iphone": ("Gradal-Scan-iPhone.ipa", "application/octet-stream")}

for key, (name, kind) in FILES.items():
    data, folder = (Path(sys.argv[1]) / name).read_bytes(), SITE / key
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    parts = []
    for i in range(0, len(data), PART):
        parts.append(f"{i // PART:03d}.part")
        (folder / parts[-1]).write_bytes(data[i:i + PART])
    (folder / "manifest.json").write_text(json.dumps({"name": name, "type": kind, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "parts": parts}), encoding="utf-8")
    print(f"{name}: {len(data) / 1e6:.1f} MB")
