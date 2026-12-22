"""Names the pictures a UI test kept after the step that took each (xcresulttool exports them under random names)."""
import json
import sys
from pathlib import Path

folder = Path(sys.argv[1])
for test in json.loads((folder / "manifest.json").read_text(encoding="utf-8")):
    for a in test.get("attachments", []):
        name, source = a.get("suggestedHumanReadableName", "").split("_0_")[0], folder / a.get("exportedFileName", "")
        if name and source.is_file():
            source.rename(folder / (name + source.suffix))
