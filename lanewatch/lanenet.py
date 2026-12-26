"""A small network that reads lane types and edges from the empty-road picture.
  train: python -m lanewatch.lanenet train [fold] [minutes]     fold 0-3 leaves a quarter of the build cameras out; 'all' uses every one
  train: python -m lanewatch.lanenet train more0 [minutes]      the same with every drawn street (MORE): more0 to more3 leave a quarter out, 'moreall' uses every one
  train: python -m lanewatch.lanenet train dino0 [minutes]      the second form with a large pretrained picture model (DINOv2, Apache 2.0) beside the small one: dino0 to dino3, dinoall
  python -m lanewatch.lanenet pack dinoall                       after training: keep only what was learned, in two files that fit in git
The first form learns only from the 129 build cameras (labels/lanes). The 45 held-out cameras and 40 later streets were tests until December 2026.
They are spent, so the second form learns from them, too. A test on unseen streets needs new ones.
"""
import json, os, sys, time
from pathlib import Path
import cv2, numpy as np, torch, torch.nn as nn, torch.nn.functional as F

ROOT = Path(__file__).resolve().parent.parent
MAIN = ["none", "travel", "bus", "bike", "parking", "loading"]
OVER = ["bus_stop", "crosswalk", "junction", "edge"]
HINT = 15                               # what the street model sees (lanewatch/street.py), given to the network as extra pictures
SIZE = (416, 512)                       # height, width the network sees
USED = "dinoall"                        # the network the system uses
SKIP = 255
BIGS = ("dino", "park")          # networks with the large picture model; park: also learned from the photos of December 2026 with parking bays and bike lanes
MORE = ["labels/lanes", "labels/heldout", "labels/v2/fresh/lanes", "labels/lanes_us", "labels/v3/lanes", "labels/v5/lanes"]
MEAN, STD = np.float32([.485, .456, .406]), np.float32([.229, .224, .225])


BIG, BIG_SIZE, BIG_LAST = "vit_base_patch14_reg4_dinov2.lvd142m", (448, 560), 4          # name, picture size, how many of its 12 blocks learn along


class Net(nn.Module):
    def __init__(s, pretrained=True, hint=True, big=False):
        super().__init__(); import timm; s.hint = hint; s.big = big
        s.b = timm.create_model("convnext_tiny.in12k_ft_in1k", pretrained=pretrained, features_only=True)
        c = s.b.feature_info.channels(); d = 96
        s.lat = nn.ModuleList(nn.Conv2d(i, d, 1) for i in c)
        s.mix = nn.ModuleList(nn.Sequential(nn.Conv2d(d, d, 3, padding=1), nn.GroupNorm(8, d), nn.GELU()) for _ in c)
        if big:
            s.v = timm.create_model(BIG, pretrained=pretrained, num_classes=0, dynamic_img_size=True, cache_dir=str(ROOT / "models/hf")); [p.requires_grad_(False) for n, p in s.v.named_parameters() if not (n.startswith("blocks.") and int(n.split(".")[1]) >= 12 - BIG_LAST) and not n.startswith("norm")]
            s.vin = nn.Sequential(nn.Conv2d(3 * 768, 256, 1), nn.GroupNorm(8, 256), nn.GELU(), nn.Conv2d(256, d, 3, padding=1))
        s.ctx = nn.Sequential(nn.AdaptiveAvgPool2d(1), nn.Conv2d(c[-1], d, 1), nn.GELU())
        s.fine = nn.Sequential(nn.Conv2d(3, 24, 3, padding=1, stride=2), nn.GELU(), nn.Conv2d(24, 24, 3, padding=1), nn.GELU())
        if hint: s.ext = nn.Sequential(nn.Conv2d(HINT, 32, 3, padding=1), nn.GELU(), nn.Conv2d(32, 32, 3, padding=2, dilation=2), nn.GELU())
        s.out = nn.Sequential(nn.Conv2d(d + 24 + 32 * hint, 64, 3, padding=1), nn.GELU(), nn.Dropout2d(.1), nn.Conv2d(64, len(MAIN) + len(OVER) + 3, 1))
    def forward(s, x, e=None):
        f = s.b(x); y = s.lat[-1](f[-1]) + s.ctx(f[-1]); y = s.mix[-1](y)
        if s.big: g = s.vin(torch.cat(s.v.forward_intermediates(F.interpolate(x, size=BIG_SIZE, mode="bilinear", align_corners=False), indices=[5, 8, 11], intermediates_only=True, norm=True), 1))
        for i in (2, 1, 0): y = s.mix[i](s.lat[i](f[i]) + (F.interpolate(g, size=f[i].shape[-2:], mode="bilinear", align_corners=False) if s.big and i else 0) + F.interpolate(y, size=f[i].shape[-2:], mode="bilinear", align_corners=False))
        q = s.fine(x); return s.out(torch.cat([F.interpolate(y, size=q.shape[-2:], mode="bilinear", align_corners=False), q] + ([s.ext(e)] if s.hint else []), 1))


def target(lanes, w, h, k=1.0, skip=()):
    m = np.zeros((h, w), np.uint8); o = np.zeros((h, w, len(OVER)), np.uint8); d = np.zeros((h, w), np.uint8); e = np.zeros((h, w), np.uint8)
    for l in lanes:
        P = [np.int32(np.round(np.float32(l["left"] + l["right"][::-1]) * k * 16))]
        if l["type"] in MAIN:
            cv2.fillPoly(m, P, MAIN.index(l["type"]), shift=4); cv2.fillPoly(d, P, dict(away=1, toward=2).get(l["dir"], 0), shift=4)
            for q in ("left", "right"): cv2.polylines(e, [np.int32(np.round(np.float32(l[q]) * k * 16))], False, 1, max(1, round(1.6 * k)), shift=4)
        else:
            a = np.ascontiguousarray(o[..., OVER.index(l["type"])]); cv2.fillPoly(a, P, 1, shift=4); o[..., OVER.index(l["type"])] = a
    o[..., 3] = e
    for a in skip: a = [np.int32(np.round(np.float32(a) * k * 16))]; cv2.fillPoly(m, a, SKIP, shift=4)          # nobody can tell what is there
    return m, o, d


def drive(cam):
    """Which side of the road they drive on: London's cameras have ids that start with 00, everything else drawn so far is from North America."""
    return "left" if cam[:2] == "00" else "right"


def load(files):
    D = []
    for f in files:
        j = json.loads(Path(f).read_text())
        if not j.get("usable", True) or not j["lanes"]: continue
        cam, v = Path(f).stem.rsplit("_", 1); d = ROOT / f"data/views/{cam}"
        bg = cv2.imread(str(d / f"{v}.png"))[:, :, ::-1]; z = d / f"{v}.npz"; st = np.load(z)["a"] if z.exists() else bg[None]
        g = d / f"{v}_street.npz"; hint = None
        if g.exists(): hint = more = g; st = np.load(g)["pics"]            # the hints stay on disk: together they take over 1 GB
        t = {l["type"] for l in j["lanes"]}; rare = 1 + ("bike" in t) + bool({"parking", "loading"} & t) + .7 * bool({"crosswalk", "bus_stop"} & t)
        if hint is not None: D.append(dict(cam=cam, bg=bg.copy(), looks=st, hint=hint, hints=more, lanes=j["lanes"], skip=j.get("skip", []), rare=rare)); continue
        D.append(dict(rare=rare, cam=cam, bg=bg.copy(), looks=st[np.unique(np.linspace(0, len(st) - 1, min(len(st), 8)).astype(int))], lanes=j["lanes"], skip=j.get("skip", [])))
    return D


def sample(D, rng):
    r = np.array([a["rare"] for a in D]); x = D[rng.choice(len(D), p=r / r.sum())]; i = -1 if rng.random() < .5 else int(rng.integers(len(x["looks"]))); im, g_ = (x["bg"], x["hint"]) if i < 0 else (x["looks"][i], x["hints"]); h, w = im.shape[:2]; k = 2.0 * 352 / w
    if isinstance(g_, Path): q = np.load(g_); g_ = (q["bg"] if i < 0 else q["looks"][i]).astype("f4")
    m, o, d = target(x["lanes"], int(w * k), int(h * k), k, x["skip"]); im = cv2.resize(im, (m.shape[1], m.shape[0]), interpolation=cv2.INTER_CUBIC); H, W = m.shape
    s = np.exp(rng.uniform(-.25, .35)); a = np.deg2rad(rng.normal(0, 3.5)); c, n = np.cos(a) * s * SIZE[1] / W, np.sin(a) * s * SIZE[1] / W; fl = rng.random() < .5
    M = np.array([[c, -n, 0], [n, c * rng.uniform(.88, 1.12), 0], [0, 0, 1]]); M[2, :2] = rng.normal(0, .00018, 2)
    q = M @ [W / 2, H / 2, 1]; q = q[:2] / q[2]; T = np.eye(3); T[:2, 2] = [SIZE[1] / 2 - q[0] + rng.normal(0, 30), SIZE[0] / 2 - q[1] + rng.normal(0, 25)]; M = T @ M
    if fl: M = np.array([[-1, 0, SIZE[1] - 1], [0, 1, 0], [0, 0, 1.0]]) @ M
    wp = lambda a, i, b=0: cv2.warpPerspective(a, M, SIZE[::-1], flags=i, borderValue=b)
    im = wp(im, cv2.INTER_LINEAR, (124, 116, 104)).astype("f4"); m = wp(m, 0); d = wp(d, 0); o = np.stack([wp(np.ascontiguousarray(o[..., i]), 0) for i in range(o.shape[2])], 0)
    q = np.diag([.5, .5, 1]) @ M @ np.diag([W / g_.shape[2], H / g_.shape[1], 1]); g_ = np.stack([cv2.warpPerspective(a, q, (SIZE[1] // 2, SIZE[0] // 2), flags=cv2.INTER_LINEAR) for a in g_]) * (rng.random() > .12) * rng.uniform(.75, 1.15)
    im = im * rng.uniform(.6, 1.35, (1, 1, 1)) * rng.uniform(.85, 1.15, (1, 1, 3)) + rng.uniform(-18, 18)
    if rng.random() < .3: im = cv2.GaussianBlur(im, (0, 0), rng.uniform(.4, 1.6))
    if rng.random() < .3: g = im.mean(2, keepdims=True); im = g + (im - g) * rng.uniform(.2, 1.5)
    im = im + rng.normal(0, rng.uniform(0, 7), im.shape); im = 255 * (np.clip(im, 0, 255) / 255) ** rng.uniform(.75, 1.35)
    return ((im / 255 - MEAN) / STD).transpose(2, 0, 1).astype("f4"), m[1::2, 1::2], o[:, 1::2, 1::2], d[1::2, 1::2] * (fl == (drive(x["cam"]) == "right")), g_.astype("f4")          # direction is taught for left-hand traffic only: London as it is, US streets mirrored


W_MAIN = torch.tensor([1, 1, 1.8, 2.5, 2.2, 3.0])


def loss_fn(y, m, o, d):
    n = len(MAIN); a, b, c = y[:, :n], y[:, n:n + 4], y[:, n + 4:]; w = W_MAIN.to(y.device)
    ok = (m != SKIP)[:, None].float(); L = F.cross_entropy(a, m, weight=w, ignore_index=SKIP); p = a.softmax(1) * ok; t = F.one_hot(m.masked_fill(m == SKIP, 0), n).permute(0, 3, 1, 2).float() * ok
    i, u = (p * t).sum((0, 2, 3)), (p + t).sum((0, 2, 3)); has = t.sum((0, 2, 3)) > 0; L = L + (1 - 2 * i / (u + 1))[has].mean()
    e = o.float(); L = L + (F.binary_cross_entropy_with_logits(b, e, pos_weight=torch.tensor([3, 3, 3, 4.0], device=y.device).view(1, 4, 1, 1), reduction="none") * ok).mean()
    q = b.sigmoid() * ok; e = e * ok; L = L + .5 * (1 - 2 * (q * e).sum((0, 2, 3)) / ((q + e).sum((0, 2, 3)) + 1)).mean()
    road = (m > 0) & (m != SKIP) & (d > 0); return L + .5 * (F.cross_entropy(c, d, reduction="none") * road).sum() / (road.sum() + 1)


def prep(img):
    x = cv2.resize(img, SIZE[::-1], interpolation=cv2.INTER_CUBIC).astype("f4"); return ((x / 255 - MEAN) / STD).transpose(2, 0, 1)


@torch.inference_mode()
def predict(net, img, dev=None, drive="left", hint=None):
    """Averages over the picture and its mirror image. Returns main (6), over (4), direction (3) as float maps at half network size.
    The network knows left-hand traffic, so for right-hand traffic the direction comes from the mirrored picture."""
    dev = dev or next(net.parameters()).device; x = torch.from_numpy(prep(img))[None].to(dev); n = len(MAIN); e = None
    if net.hint: e = torch.from_numpy(np.asarray(hint if hint is not None else see(img), "f4"))[None].to(dev)
    y = net(x, e)
    f = net(x.flip(3), e.flip(3) if e is not None else None).flip(3); way = (y if drive == "left" else f)[0, n + 4:]; y = (y + f) / 2
    return y[0, :n].softmax(0).cpu().numpy(), y[0, n:n + 4].sigmoid().cpu().numpy(), way.softmax(0).cpu().numpy()


_street = None
def see(img):
    """The street model's view of this picture."""
    global _street
    from .street import Street
    _street = _street or Street(); return _street(img.copy())


def folds(files, k=4):
    import hashlib; f = sorted(files, key=lambda p: hashlib.md5(Path(p).stem.encode()).hexdigest()); return [f[i::k] for i in range(k)]


def drawn():
    return [str(p) for d in MORE for p in sorted((ROOT / d).glob("*.json"))]


def left_out(fold):
    """The drawn streets that a network of the second form has never seen. The split is kept in models/folds_more.json, so it stays the same when streets are
    added. Streets drawn later are in none of the four parts: none of the four networks has seen them. Delete the file before training more0 to more3 again."""
    if fold[4:] == "all": return []
    f = ROOT / "models/folds_more.json"
    if not f.exists(): f.write_text(json.dumps([[Path(p).relative_to(ROOT).as_posix() for p in q] for q in folds(drawn())], indent=0))
    mine = [str(ROOT / p) for p in json.loads(f.read_text())[int(fold[4:])] if (ROOT / p).exists()]
    if fold.startswith("park"): mine += folds([p for p in drawn() if "/v5/" in Path(p).as_posix()])[int(fold[4:])]          # the photos of December 2026 are split too: dino0 to dino3 never saw any of them
    return mine


def score(net, D):
    I, U = np.zeros(len(MAIN)), np.zeros(len(MAIN)); io, uo = np.zeros(4), np.zeros(4)
    for x in D:
        a, b, _ = predict(net, x["bg"], hint=np.load(x["hint"])["bg"] if x.get("hint") else None); h, w = a.shape[1:]; m, o, _ = target([{**l, "left": (np.float32(l["left"]) * [w / x["bg"].shape[1], h / x["bg"].shape[0]]).tolist(), "right": (np.float32(l["right"]) * [w / x["bg"].shape[1], h / x["bg"].shape[0]]).tolist()} for l in x["lanes"]], w, h)
        p = a.argmax(0); ok = np.ones(p.shape, np.uint8)
        for s in x.get("skip", []): cv2.fillPoly(ok, [np.int32(np.float32(s) * [w / x["bg"].shape[1], h / x["bg"].shape[0]])], 0)
        ok = ok > 0
        for c in range(len(MAIN)): I[c] += ((p == c) & (m == c) & ok).sum(); U[c] += (((p == c) | (m == c)) & ok).sum()
        for c in range(4): io[c] += ((b[c] > .5) & (o[..., c] > 0) & ok).sum(); uo[c] += (((b[c] > .5) | (o[..., c] > 0)) & ok).sum()
    return dict(zip(MAIN + OVER, np.round(np.r_[I / np.maximum(U, 1), io / np.maximum(uo, 1)], 2).tolist()))


def train(fold="all", minutes=20, batch=2, seed=0):
    from .light import keep; keep()
    big = fold.startswith(BIGS)
    if fold.startswith(("more",) + BIGS): files = drawn(); val = left_out(fold); same = {x for i in range(4) for x in left_out(f"{fold[:4]}{i}")}; files = [f for f in files if not big or fold[4:] == "all" or f in same]          # the same streets as more0 to more3, so the two can be compared
    else: files = [str(p) for p in (ROOT / "labels/lanes").glob("*.json")]; val = [] if fold == "all" else folds(files)[int(fold)]
    dev = "cuda"; D = load([f for f in files if f not in val]); V = load(val); print(len(D), "to learn from,", len(V), "left out", flush=True)
    torch.manual_seed(seed); rng = np.random.default_rng(seed); net = Net(big=big).to(dev); back = list(net.b.parameters()); deep = [p for p in net.v.parameters() if p.requires_grad] if big else []; ids = {id(p) for p in back} | ({id(p) for p in net.v.parameters()} if big else set())
    opt = torch.optim.AdamW([dict(params=back, lr=1e-4), dict(params=[p for p in net.parameters() if id(p) not in ids], lr=6e-4)] + ([dict(params=deep, lr=2e-5)] if big else []), weight_decay=.03)
    base = [g["lr"] for g in opt.param_groups]; ema = Net(False, big=big).to(dev); ema.load_state_dict(net.state_dict()); t0, n, tot = time.time(), 0, 0.0
    torch.cuda.set_per_process_memory_fraction(.62); out = ROOT / f"models/lanenet2_{fold}.pt"; out.parent.mkdir(exist_ok=True); half = ROOT / f"data/state/train_{fold}.pt"; what = [[Path(f).stem for f in files], minutes, batch, seed]
    if half.exists() and (h := torch.load(half, map_location=dev, weights_only=False))["what"] == what:          # stopped halfway by a crash: go on from there
        net.load_state_dict(h["net"]); ema.load_state_dict(h["ema"]); opt.load_state_dict(h["opt"]); n = h["n"]; t0 -= h["spent"]; rng = np.random.default_rng([seed, n]); print("going on at step", n, flush=True)
    else: print("start", flush=True)
    kept = time.time(); from concurrent.futures import ThreadPoolExecutor; pool = ThreadPoolExecutor(1); draw = lambda: [sample(D, rng) for _ in range(batch)]; nxt = pool.submit(draw)          # the next pictures are prepared while the card works
    while (p := (time.time() - t0) / (60 * minutes)) < 1:
        for g, b in zip(opt.param_groups, base): g["lr"] = b * min(1, (n + 1) / 100) * (.02 + .98 * .5 * (1 + np.cos(np.pi * p)))
        b = nxt.result(); nxt = pool.submit(draw); x, m, o, d, e = (torch.from_numpy(np.stack(a)).to(dev) for a in zip(*b))
        with torch.autocast("cuda", torch.bfloat16, enabled=big): y = net(x, e)          # half precision: five times as fast with the big model
        L = loss_fn(y.float(), m.long(), o, d.long()); (L / 2).backward(); n += 1; tot += L.item()
        if n % 2: continue                                   # small batches fit the 4 GB card: step every second one
        nn.utils.clip_grad_norm_(net.parameters(), 1.0); opt.step(); opt.zero_grad()
        with torch.no_grad():
            k = min(.997, (n / 2 + 1) / (n / 2 + 12))
            for a, c in zip(ema.parameters(), net.parameters()): a.lerp_(c, 1 - k)
        if n % 100 == 0: print(n, round(tot / 100, 3), f"{(time.time()-t0)/60:.1f} min", score(ema.eval(), V) if V and n % 600 == 0 else "", f"{torch.cuda.max_memory_allocated()/1e6:.0f} MB", flush=True); tot = 0
        if time.time() - kept > 90:
            spent = time.time() - t0; torch.save(dict(what=what, net=net.state_dict(), ema=ema.state_dict(), opt=opt.state_dict(), n=n, spent=spent), half.with_suffix(".part")); os.replace(half.with_suffix(".part"), half); kept = time.time()
    torch.save({k: v.half() if v.is_floating_point() else v for k, v in ema.state_dict().items()}, out)
    half.unlink(missing_ok=True)
    if V: print("left-out cameras:", score(ema.eval(), V))


def base():
    """The large picture model as it was published. The first time it is downloaded (346 MB), after that it is read from models/hf."""
    import timm; return {"v." + k: v.half() for k, v in timm.create_model(BIG, pretrained=True, num_classes=0, dynamic_img_size=True, cache_dir=str(ROOT / "models/hf")).state_dict().items()}


def pack(fold):
    """Only what was learned here, in two files under 100 MB, so they fit in git: the rest is the published model, unchanged."""
    f = ROOT / f"models/lanenet2_{fold}.pt"; w = torch.load(f, map_location="cpu"); b = base(); w = {k: v for k, v in w.items() if k not in b or not torch.equal(v, b[k])}
    torch.save({k: v for k, v in w.items() if k[:2] == "v."}, f.with_suffix(".large.pt")); torch.save({k: v for k, v in w.items() if k[:2] != "v."}, f)


def get(fold=USED):
    f = ROOT / f"models/lanenet2_{fold}.pt"; w = torch.load(f, map_location="cpu"); g = f.with_suffix(".large.pt")
    if g.exists(): w = {**base(), **torch.load(g, map_location="cpu"), **w}
    n = Net(False, big=fold.startswith(BIGS)); n.load_state_dict({k: v.float() if v.is_floating_point() else v for k, v in w.items()}); return n.to(os.environ.get("LANE_DEVICE") or ("cuda" if torch.cuda.is_available() else "cpu")).eval()


if __name__ == "__main__": pack(sys.argv[2]) if sys.argv[1:2] == ["pack"] else train(sys.argv[2] if len(sys.argv) > 2 else "all", float(sys.argv[3]) if len(sys.argv) > 3 else 20)
