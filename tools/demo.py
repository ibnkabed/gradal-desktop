"""Runs the window's page in a browser with invented classes, tests and grades: for looking at the design and for the
pictures of the README, the site and the video. Nothing of the teacher's own data is touched.

    python tools/demo.py [ar|en] [port]        then open http://127.0.0.1:<port>/
"""
import os
import random
import sys
import tempfile
from pathlib import Path

LANGUAGE = sys.argv[1] if len(sys.argv) > 1 else "ar"
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8791
HOME = Path(tempfile.mkdtemp(prefix="gradal-demo-"))
os.environ.update(GRADAL_DATA=str(HOME / "data"), GRADAL_DOCUMENTS=str(HOME / "docs"), GRADAL_KEYS="memory", GRADAL_LANG=LANGUAGE)
sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "app"), str(Path(__file__).resolve().parents[1] / "app" / "tests")]

import uvicorn  # noqa: E402

import demo_data  # noqa: E402
from gd import paths  # noqa: E402
from gd.server import build_app  # noqa: E402
from gd.service import Service  # noqa: E402
from gd.store import Store  # noqa: E402

random.seed(7)
paths.ensure()
service = Service(Store(paths.DATA))
service.opens = False
demo_data.fill(service, LANGUAGE)
uvicorn.run(build_app(service, "demo"), host="127.0.0.1", port=PORT, log_level="warning")
