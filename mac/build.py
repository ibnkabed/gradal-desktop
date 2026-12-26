"""Builds Gradal Desktop for Mac on a macOS runner (.github/workflows/mac.yml): no Mac is needed here.

    python mac/build.py       ->  mac/dist/Gradal Desktop.app and mac/dist/Gradal-Desktop-Mac.dmg

The app is signed ad hoc only (no Apple Developer Program): the first open needs
System Settings › Privacy & Security › «Open Anyway».
"""
import shutil
import subprocess
import sys
from pathlib import Path

MAC = Path(__file__).resolve().parent
REPO = MAC.parent
APP, DIST, WORK = REPO / "app", MAC / "dist", MAC / "build"
NAME = "Gradal Desktop"
BUNDLE, DMG = DIST / f"{NAME}.app", DIST / "Gradal-Desktop-Mac.dmg"
LEAVE_OUT = ("pytest", "IPython", "tkinter", "pystray", "numpy", "cv2", "matplotlib")

sys.path.insert(0, str(APP))
from gd.paths import VERSION  # noqa: E402


def build_app() -> None:
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--name", NAME,
        "--icon", str(APP / "assets" / "app.png"), "--osx-bundle-identifier", "io.github.ibnkabed.gradaldesktop",
        "--paths", str(APP), "--add-data", f"{APP / 'static'}:static", "--add-data", f"{APP / 'assets'}:assets",
        "--add-data", f"{REPO / 'shared'}:shared", "--collect-submodules", "uvicorn", "--collect-submodules", "webview",
        "--hidden-import", "keyring.backends.macOS", "--copy-metadata", "keyring", "--collect-data", "fpdf",
        *(x for name in LEAVE_OUT for x in ("--exclude-module", name)),
        "--distpath", str(DIST), "--workpath", str(WORK), "--specpath", str(WORK), str(MAC / "main.py"),
    ], check=True, cwd=MAC)
    info = BUNDLE / "Contents" / "Info.plist"
    for key, value in (("CFBundleShortVersionString", VERSION), ("LSMinimumSystemVersion", "12.0"),
                       ("NSHumanReadableCopyright", "Copyright (c) 2026 IbnKabed"),
                       ("NSLocalNetworkUsageDescription", "Your phone sends the grades to this computer over your own Wi-Fi.")):
        subprocess.run(["plutil", "-replace", key, "-string", value, str(info)], check=True)
    shutil.copy(REPO / "LICENSE", BUNDLE / "Contents" / "Resources" / "LICENSE.txt")
    # A new build number each time, written before the signature.
    subprocess.run([sys.executable, str(REPO / "ci" / "version_guard.py"), "number", str(info)], check=True)
    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(BUNDLE)], check=True)   # ad hoc


def build_dmg() -> None:
    stage = WORK / "dmg"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    subprocess.run(["ditto", str(BUNDLE), str(stage / BUNDLE.name)], check=True)
    (stage / "Applications").symlink_to("/Applications")
    DMG.unlink(missing_ok=True)
    subprocess.run(["hdiutil", "create", "-volname", NAME, "-srcfolder", str(stage), "-ov", "-format", "UDZO", str(DMG)], check=True)


if __name__ == "__main__":
    build_app()
    build_dmg()
    print(DMG, DMG.stat().st_size)
