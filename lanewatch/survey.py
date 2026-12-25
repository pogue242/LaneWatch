"""One still from every available camera, and numbered contact sheets to look through."""
import json, subprocess, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from PIL import Image, ImageDraw
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data/survey"; (OUT / "stills").mkdir(parents=True, exist_ok=True)
subprocess.run(["curl", "-sf", "-m", "60", "https://api.tfl.gov.uk/Place/Type/JamCam", "-o", str(OUT / "jamcam.json")], check=True)
raw = (OUT / "jamcam.json").read_bytes()
cams = []
for c in json.loads(raw):
    p = {a["key"]: a["value"] for a in c["additionalProperties"]}
    if p.get("available") == "true":
        cams.append(dict(id=c["id"], name=c["commonName"], lat=c["lat"], lon=c["lon"], view=p.get("view"), img=p["imageUrl"]))
def get(c):
    f = OUT / "stills" / (c["id"] + ".jpg")
    try: f.write_bytes(urllib.request.urlopen(c["img"], timeout=30).read()); return True
    except Exception: return False
with ThreadPoolExecutor(6) as ex: ok = list(ex.map(get, cams))
(OUT / "available.json").write_text(json.dumps(cams))
W, H, N = 252, 206, 30
for s in range(0, len(cams), N):
    sheet = Image.new("RGB", (W * 6, H * 5), "white"); d = ImageDraw.Draw(sheet)
    for k, c in enumerate(cams[s:s + N]):
        x, y = k % 6 * W, k // 6 * H
        try: sheet.paste(Image.open(OUT / "stills" / (c["id"] + ".jpg")).convert("RGB").resize((W - 4, H - 14)), (x, y + 12))
        except Exception: pass
        d.text((x + 2, y), f"{s+k} {c['name'][:36]}", fill="black")
    sheet.save(OUT / f"sheet_{s//N:02d}.jpg", quality=85)
print(len(cams), sum(ok))
