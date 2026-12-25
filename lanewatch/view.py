"""Is the clip usable, and is the camera still pointing the same way?"""
import cv2, numpy as np


def broken(f):
    """Broken stream: rows repeat downwards while still varying sideways."""
    g = f[24:-20].astype(np.int16).mean(2)
    return float(((np.abs(np.diff(g, axis=0)).mean(1) < 0.6) & (np.abs(np.diff(g, axis=1)).mean(1)[1:] > 4)).mean()) > 0.12


def quality(F):
    """F: list of RGB frames. Returns (status, details). status: ok, frozen, offline, corrupt, poor."""
    a = np.stack(F[:: max(1, len(F) // 8)]).astype(np.int16); g = a.mean(3)
    body = g[:, 24:-20]
    grey = (np.abs(a[0] - 128).max(2) < 8).mean()
    if grey > 0.5: return "offline", dict(grey=round(float(grey), 2))
    move = np.abs(np.diff(body, axis=0)).mean()
    sharp = float(np.median([cv2.Laplacian(x.astype("f4"), cv2.CV_32F).std() for x in body]))
    d = dict(sharp=round(sharp, 1), move=round(float(move), 2), light=round(float(body.mean()), 1))
    if move < 0.02: return "frozen", d
    if sharp < 6: return "poor", d
    return "ok", d


def mask(shape):
    """Parts of a TfL picture that are captions, not street."""
    h, w = shape[:2]; m = np.full((h, w), 255, np.uint8)
    m[: int(.05 * h), :] = 0; m[: int(.13 * h), int(.73 * w):] = 0; m[int(.93 * h):, :] = 0; m[int(.04 * h):int(.16 * h), : int(.2 * w)] = 0
    return m


_sift = cv2.SIFT_create(1500, contrastThreshold=0.015)


def features(img):
    g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY); g = cv2.createCLAHE(3, (6, 6)).apply(g)
    g = cv2.resize(g, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    k, d = _sift.detectAndCompute(g, cv2.resize(mask(img.shape), (g.shape[1], g.shape[0]), interpolation=0))
    return (np.float32([p.pt for p in k]) / 2 if k else np.zeros((0, 2), "f4")), d


def align(fa, fb):
    """Homography taking picture a onto b. Returns (H, inliers, mean corner shift in pixels) or None."""
    if fa[1] is None or fb[1] is None or len(fa[0]) < 12 or len(fb[0]) < 12: return None
    m = cv2.BFMatcher().knnMatch(fa[1], fb[1], k=2)
    m = [x[0] for x in m if len(x) == 2 and x[0].distance < 0.78 * x[1].distance]
    if len(m) < 12: return None
    A = np.float32([fa[0][x.queryIdx] for x in m]); B = np.float32([fb[0][x.trainIdx] for x in m])
    H, ok = cv2.estimateAffinePartial2D(A, B, ransacReprojThreshold=2.5, maxIters=4000)
    if H is None: return None
    n = int(ok.sum())
    if n < 12: return None
    H = np.vstack([H, [0, 0, 1]])
    c = np.float32([[40, 60], [310, 60], [40, 260], [310, 260]]).reshape(-1, 1, 2)
    s = float(np.hypot(*(cv2.perspectiveTransform(c, H) - c).reshape(-1, 2).T).mean())
    return H, n, s


def shake(F):
    """Frame-to-first shift (x, y) for each frame, from fixed corners."""
    g0 = cv2.cvtColor(F[0], cv2.COLOR_RGB2GRAY); p0 = cv2.goodFeaturesToTrack(g0, 150, 0.01, 8, mask=mask(g0.shape))
    out = np.zeros((len(F), 2))
    if p0 is None: return out
    for i, f in enumerate(F[1:], 1):
        p, st, _ = cv2.calcOpticalFlowPyrLK(g0, cv2.cvtColor(f, cv2.COLOR_RGB2GRAY), p0, None, winSize=(15, 15))
        ok = st.ravel() == 1
        if ok.sum() > 20: out[i] = np.median((p - p0).reshape(-1, 2)[ok], 0)
    return out
