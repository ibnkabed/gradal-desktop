"""Builds Gradal Desktop as one exe: dist/Gradal-Desktop.exe, with its SHA-256 beside it.

    python tools/build_windows.py
"""
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC, DIST, WORK = ROOT / "app", ROOT / "dist", ROOT / "build"
LEAVE_OUT = ("pytest", "IPython", "tkinter", "numpy", "cv2", "matplotlib", "playwright", "pandas", "scipy")


def main() -> None:
    subprocess.run([sys.executable, str(ROOT / "ci" / "version_guard.py"), "build", "Desktop"], check=True)
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed", "--name", "Gradal-Desktop",
        "--icon", str(SRC / "assets" / "app.ico"), "--version-file", str(ROOT / "tools" / "version_info.txt"),
        "--add-data", f"{SRC / 'static'};static", "--add-data", f"{SRC / 'assets'};assets", "--add-data", f"{ROOT / 'shared'};shared",
        "--collect-submodules", "uvicorn", "--hidden-import", "pystray._win32", "--hidden-import", "keyring.backends.Windows",
        "--hidden-import", "win32timezone", "--copy-metadata", "keyring", "--collect-data", "fpdf",
        *(x for name in LEAVE_OUT for x in ("--exclude-module", name)),
        "--distpath", str(DIST), "--workpath", str(WORK), "--specpath", str(WORK), str(SRC / "main.py"),
    ], check=True, cwd=SRC)
    exe = DIST / "Gradal-Desktop.exe"
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    exe.with_suffix(".exe.sha256").write_text(f"{digest}  {exe.name}\n", encoding="utf-8")
    print(exe.name, exe.stat().st_size, digest)


if __name__ == "__main__":
    main()
