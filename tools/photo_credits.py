"""Writes footage/PHOTOS.md, the credits of every street photo, from labels/v3, v5 and v3_test (tasks.json).
  python tools/photo_credits.py          tools/photos.py also runs it after adding photos"""
import json
from pathlib import Path
R = Path(__file__).resolve().parent.parent


def write():
    o = ["# Street photos", "", "From Wikimedia Commons, made smaller, with the people and license plates that were detected blurred. On December 31, 2026 they were blurred again, more thoroughly, and all looked at. Each photo keeps its own license."]
    for d, name in (("v3", "For training"), ("v5", "For training, December 2026"), ("v3_test", "For the locked test")):
        T = json.loads((R / f"labels/{d}/tasks.json").read_text(encoding="utf8")); o += ["", f"## {name}", "", "| Picture | By | License | Source |", "|---|---|---|---|"]
        for i, t in T.items():
            if t.get("source"): o.append(f"| `data/views/{i}/0.png` | {' '.join(t['credit'].split()).replace('|', '/')} | {t['license']} | {t['source']} |")
    (R / "footage/PHOTOS.md").write_text("\n".join(o) + "\n", encoding="utf8"); return sum("commons.wikimedia" in x for x in o)


if __name__ == "__main__": print(write(), "photos")
