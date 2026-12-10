"""Single-stroke letter recognizer ($1 Unistroke algorithm).

Adapted for letter recognition:
  - No rotation normalization (letters have fixed orientation)
  - Uniform scaling (preserves aspect ratio)
  - Trail smoothing to handle hand-tracking jitter
  - Multiple templates per letter for robustness
"""

import math
import os
import json

NUM_POINTS = 64
SQUARE_SIZE = 250.0
HALF_DIAG = math.sqrt(SQUARE_SIZE ** 2 + SQUARE_SIZE ** 2) / 2
MIN_SCORE = 0.45


def _dist(a, b):
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2)


def _path_len(pts):
    return sum(_dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def _centroid(pts):
    n = len(pts)
    return (sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n)


def _smooth(points, window=5):
    """Moving-average smoothing to remove hand-tracking jitter."""
    if len(points) <= window:
        return list(points)
    half = window // 2
    out = []
    for i in range(len(points)):
        lo = max(0, i - half)
        hi = min(len(points), i + half + 1)
        sx = sum(p[0] for p in points[lo:hi]) / (hi - lo)
        sy = sum(p[1] for p in points[lo:hi]) / (hi - lo)
        out.append((sx, sy))
    return out


def _dedupe(points, eps=1e-6):
    """Remove consecutive duplicate points."""
    if not points:
        return points
    out = [points[0]]
    for p in points[1:]:
        if _dist(out[-1], p) > eps:
            out.append(p)
    return out if len(out) >= 2 else points


def _resample(points, n):
    total = _path_len(points)
    if total < 1e-6:
        return [points[0]] * n
    interval = total / (n - 1)
    new = [points[0]]
    D = 0.0
    pts = [p for p in points]
    i = 1
    while i < len(pts) and len(new) < n:
        d = _dist(pts[i - 1], pts[i])
        if D + d >= interval:
            t = (interval - D) / max(d, 1e-9)
            px = pts[i - 1][0] + t * (pts[i][0] - pts[i - 1][0])
            py = pts[i - 1][1] + t * (pts[i][1] - pts[i - 1][1])
            new.append((px, py))
            pts.insert(i, (px, py))
            D = 0.0
        else:
            D += d
        i += 1
    while len(new) < n:
        new.append(pts[-1])
    return new[:n]


def _scale_uniform(pts, size):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    w = max(max(xs) - min(xs), 1e-6)
    h = max(max(ys) - min(ys), 1e-6)
    s = size / max(w, h)
    return [(p[0] * s, p[1] * s) for p in pts]


def _translate_to_origin(pts):
    c = _centroid(pts)
    return [(p[0] - c[0], p[1] - c[1]) for p in pts]


def _path_distance(a, b):
    n = min(len(a), len(b))
    return sum(_dist(a[i], b[i]) for i in range(n)) / max(n, 1)


def _prepare(points):
    pts = _resample(points, NUM_POINTS)
    pts = _scale_uniform(pts, SQUARE_SIZE)
    pts = _translate_to_origin(pts)
    return pts


# ── Templates ────────────────────────────────────────────────
# (letter, key-points on a 100x100 grid, single continuous stroke)

_RAW = [
    # A: up to peak, down, crossbar
    ("A", [(0, 100), (50, 0), (100, 100), (75, 50), (25, 50)]),
    ("A", [(10, 100), (50, 0), (90, 100), (70, 50), (30, 50)]),
    # A: just the triangle (no crossbar — common quick draw)
    ("A", [(0, 100), (50, 0), (100, 100)]),

    # B: down left side, two bumps
    ("B", [(0, 100), (0, 0), (60, 0), (80, 10), (80, 40), (60, 50),
           (0, 50), (60, 50), (80, 60), (80, 90), (60, 100), (0, 100)]),
    # B: simplified — down, big curve
    ("B", [(0, 0), (0, 100), (70, 100), (90, 70), (70, 50), (90, 30), (70, 0), (0, 0)]),

    # C: arc
    ("C", [(80, 10), (50, 0), (20, 10), (0, 40), (0, 60), (20, 90), (50, 100), (80, 90)]),
    ("C", [(90, 20), (60, 0), (20, 0), (0, 30), (0, 70), (20, 100), (60, 100), (90, 80)]),
    # C: quick arc
    ("C", [(80, 0), (20, 0), (0, 50), (20, 100), (80, 100)]),

    # D: down then curve right and back
    ("D", [(0, 0), (0, 100), (40, 100), (80, 80), (100, 50), (80, 20), (40, 0), (0, 0)]),
    ("D", [(0, 0), (0, 100), (60, 100), (100, 50), (60, 0), (0, 0)]),

    # E: across top, down, middle bar, down, across bottom
    ("E", [(80, 0), (0, 0), (0, 50), (60, 50), (0, 50), (0, 100), (80, 100)]),
    # E as backward 3
    ("E", [(80, 0), (20, 0), (0, 20), (20, 50), (0, 80), (20, 100), (80, 100)]),

    # F: across top, down, middle bar, down
    ("F", [(80, 0), (0, 0), (0, 50), (50, 50), (0, 50), (0, 100)]),

    # G: C-shape plus inward bar
    ("G", [(80, 10), (50, 0), (20, 10), (0, 40), (0, 60), (20, 90),
           (50, 100), (80, 90), (80, 50), (50, 50)]),

    # H: down, up to crossbar, right, down
    ("H", [(0, 0), (0, 100), (0, 50), (100, 50), (100, 0), (100, 100)]),

    # I: serifs + vertical
    ("I", [(30, 0), (70, 0), (50, 0), (50, 100), (30, 100), (70, 100)]),
    # I: simple vertical
    ("I", [(50, 0), (50, 100)]),

    # J: across top, down, curve left
    ("J", [(20, 0), (80, 0), (50, 0), (50, 80), (30, 100), (10, 80)]),
    # J: simple hook
    ("J", [(50, 0), (50, 80), (30, 100), (10, 80)]),

    # K: down, up to middle, out up-right, back, out down-right
    ("K", [(0, 0), (0, 100), (0, 50), (80, 0), (0, 50), (80, 100)]),

    # L: down then right
    ("L", [(0, 0), (0, 100), (80, 100)]),
    ("L", [(0, 0), (0, 100), (100, 100)]),

    # M: up, down-right, up-right, down
    ("M", [(0, 100), (0, 0), (50, 60), (100, 0), (100, 100)]),
    ("M", [(0, 100), (0, 0), (50, 50), (100, 0), (100, 100)]),

    # N: up, diagonal down-right, up
    ("N", [(0, 100), (0, 0), (100, 100), (100, 0)]),

    # O: circle from top (counter-clockwise)
    ("O", [(50, 0), (20, 10), (0, 40), (0, 60), (20, 90), (50, 100),
           (80, 90), (100, 60), (100, 40), (80, 10), (50, 0)]),
    # O: circle from top (clockwise)
    ("O", [(50, 0), (80, 10), (100, 40), (100, 60), (80, 90), (50, 100),
           (20, 90), (0, 60), (0, 40), (20, 10), (50, 0)]),
    # O: circle from right (clockwise)
    ("O", [(100, 50), (90, 80), (60, 100), (30, 100), (0, 80),
           (0, 50), (0, 20), (30, 0), (60, 0), (90, 20), (100, 50)]),
    # O: circle from right (counter-clockwise)
    ("O", [(100, 50), (90, 20), (60, 0), (30, 0), (0, 20),
           (0, 50), (0, 80), (30, 100), (60, 100), (90, 80), (100, 50)]),
    # O: circle from bottom
    ("O", [(50, 100), (80, 90), (100, 60), (100, 40), (80, 10),
           (50, 0), (20, 10), (0, 40), (0, 60), (20, 90), (50, 100)]),
    # O: oval / rough circle
    ("O", [(50, 0), (0, 50), (50, 100), (100, 50), (50, 0)]),

    # P: up, across, bump, back to middle
    ("P", [(0, 100), (0, 0), (60, 0), (80, 15), (80, 35), (60, 50), (0, 50)]),

    # Q: circle + tail
    ("Q", [(50, 0), (20, 10), (0, 40), (0, 60), (20, 90), (50, 100),
           (80, 90), (100, 60), (100, 40), (80, 10), (50, 0), (70, 85), (100, 110)]),

    # R: up, bump, diagonal down
    ("R", [(0, 100), (0, 0), (60, 0), (80, 15), (80, 35), (60, 50), (0, 50), (80, 100)]),

    # S: double curve
    ("S", [(80, 15), (60, 0), (30, 0), (10, 15), (10, 35), (30, 50),
           (60, 50), (80, 65), (80, 85), (60, 100), (30, 100), (10, 85)]),
    ("S", [(70, 10), (40, 0), (10, 10), (10, 40), (40, 50),
           (70, 60), (70, 90), (40, 100), (10, 90)]),
    # S: quick S
    ("S", [(80, 0), (20, 0), (0, 25), (50, 50), (100, 75), (80, 100), (20, 100)]),

    # T: across top, then down center
    ("T", [(0, 0), (100, 0), (50, 0), (50, 100)]),

    # U: down, curve, up
    ("U", [(0, 0), (0, 80), (20, 100), (80, 100), (100, 80), (100, 0)]),
    # U: quick U
    ("U", [(0, 0), (0, 100), (100, 100), (100, 0)]),

    # V: down-right, up-right
    ("V", [(0, 0), (50, 100), (100, 0)]),
    ("V", [(10, 0), (50, 100), (90, 0)]),

    # W: down, up, down, up
    ("W", [(0, 0), (25, 100), (50, 40), (75, 100), (100, 0)]),

    # X: diagonal, back to center, opposite diagonal
    ("X", [(0, 0), (100, 100), (50, 50), (0, 100), (100, 0)]),
    ("X", [(0, 0), (100, 100), (50, 50), (100, 0), (0, 100)]),

    # Y: two arms to center, then down
    ("Y", [(0, 0), (50, 50), (100, 0), (50, 50), (50, 100)]),

    # Z: across, diagonal, across
    ("Z", [(0, 0), (100, 0), (0, 100), (100, 100)]),

    # Special: horizontal line = space
    ("_SPC", [(0, 50), (100, 50)]),

    # Special: left arrow = backspace
    ("_DEL", [(100, 50), (0, 50), (25, 25), (0, 50), (25, 75)]),
    ("_DEL", [(100, 50), (0, 50), (20, 30)]),
]

# Pre-process all templates
TEMPLATES = [(name, _prepare(pts)) for name, pts in _RAW]


def _match_all(points):
    """Score every template, return best per letter sorted by score."""
    points = _smooth(points, 7)
    points = _dedupe(points)

    if len(points) < 5:
        return []

    pts = _prepare(points)

    best = {}
    for name, tmpl in TEMPLATES:
        d = _path_distance(pts, tmpl)
        score = max(0, 1 - d / HALF_DIAG)
        if name not in best or score > best[name]:
            best[name] = score

    return sorted(best.items(), key=lambda x: -x[1])


def recognize(points):
    """Recognize a drawn stroke. Returns (letter, score) or (None, 0)."""
    if len(points) < 8:
        return None, 0

    ranked = _match_all(points)
    if not ranked:
        return None, 0

    name, score = ranked[0]
    if score < MIN_SCORE:
        return None, score
    return name, score


def recognize_top(points, n=5):
    """Return top N unique matches with scores (for debugging)."""
    if len(points) < 8:
        return []
    return _match_all(points)[:n]
