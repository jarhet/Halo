"""Virtual QWERTY keyboard — layout, hit testing, and rendering."""

import cv2

ROWS = [
    list("QWERTYUIOP"),
    list("ASDFGHJKL"),
    list("ZXCVBNM") + ["DEL"],
    ["SPACE"],
]
ROW_OFFSETS = [0.0, 0.03, 0.06, 0.0]

# Default keyboard zone in normalized camera coordinates
DEFAULT_BOUNDS = (0.03, 0.58, 0.97, 0.96)  # left, top, right, bottom

# Colors (BGR)
C_KEY_BG = (45, 45, 50)
C_KEY_BORDER = (100, 100, 110)
C_KEY_TEXT = (220, 220, 230)
C_HOVER_BG = (140, 120, 20)
C_HOVER_BORDER = (220, 190, 40)
C_HIT_BG = (40, 200, 90)
C_HIT_BORDER = (100, 255, 160)
C_HOME_DOT = (80, 180, 255)


HOME_KEYS = {"F", "J"}


class Key:
    __slots__ = ("label", "char", "cx", "cy", "w", "h")

    def __init__(self, label, cx, cy, w, h):
        self.label = label
        self.cx = cx
        self.cy = cy
        self.w = w
        self.h = h
        if label == "SPACE":
            self.char = " "
        elif label == "DEL":
            self.char = "\b"
        else:
            self.char = label.lower()

    def hit(self, px, py):
        return abs(px - self.cx) < self.w / 2 and abs(py - self.cy) < self.h / 2

    def corners(self, fw, fh):
        x1 = int((self.cx - self.w / 2) * fw)
        y1 = int((self.cy - self.h / 2) * fh)
        x2 = int((self.cx + self.w / 2) * fw)
        y2 = int((self.cy + self.h / 2) * fh)
        return x1, y1, x2, y2


class VirtualKeyboard:
    def __init__(self):
        self.keys: list[Key] = []
        self._hits: set[str] = set()
        self._hovers: set[str] = set()
        self.bounds = DEFAULT_BOUNDS  # (left, top, right, bottom) normalized
        self._build()

    def set_bounds(self, left, top, right, bottom):
        self.bounds = (
            min(left, right),
            min(top, bottom),
            max(left, right),
            max(top, bottom),
        )
        self._build()

    def _build(self):
        self.keys.clear()
        kb_left, kb_top, kb_right, kb_bot = self.bounds

        n_rows = len(ROWS)
        row_h = (kb_bot - kb_top) / n_rows
        kh = row_h * 0.80
        kb_w = kb_right - kb_left
        kb_cx = (kb_left + kb_right) / 2

        for ri, row in enumerate(ROWS):
            cy = kb_top + row_h * (ri + 0.5)
            off = ROW_OFFSETS[ri] * (kb_w / 0.94)

            if row == ["SPACE"]:
                self.keys.append(Key("SPACE", kb_cx, cy, kb_w * 0.47, kh))
                continue

            usable = kb_w - off * 2
            cell_w = usable / len(row)
            kw = cell_w * 0.88

            for ki, lbl in enumerate(row):
                cx = kb_left + off + cell_w * (ki + 0.5)
                w = kw * 1.25 if lbl == "DEL" else kw
                self.keys.append(Key(lbl, cx, cy, w, kh))

    def key_at(self, x, y):
        for k in self.keys:
            if k.hit(x, y):
                return k
        return None

    def mark_hit(self, label):
        self._hits.add(label)

    def mark_hover(self, label):
        self._hovers.add(label)

    def draw(self, frame):
        fh, fw = frame.shape[:2]
        overlay = frame.copy()

        for k in self.keys:
            x1, y1, x2, y2 = k.corners(fw, fh)

            if k.label in self._hits:
                bg, border = C_HIT_BG, C_HIT_BORDER
            elif k.label in self._hovers:
                bg, border = C_HOVER_BG, C_HOVER_BORDER
            else:
                bg, border = C_KEY_BG, C_KEY_BORDER

            # Rounded rect approximation
            cv2.rectangle(overlay, (x1 + 2, y1 + 2), (x2 - 2, y2 - 2), bg, -1)

        cv2.addWeighted(overlay, 0.65, frame, 0.35, 0, frame)

        for k in self.keys:
            x1, y1, x2, y2 = k.corners(fw, fh)

            if k.label in self._hits:
                border = C_HIT_BORDER
            elif k.label in self._hovers:
                border = C_HOVER_BORDER
            else:
                border = C_KEY_BORDER

            cv2.rectangle(frame, (x1 + 2, y1 + 2), (x2 - 2, y2 - 2), border, 1)

            # Key label
            font = cv2.FONT_HERSHEY_SIMPLEX
            sc = 0.42 if len(k.label) > 1 else 0.52
            ts = cv2.getTextSize(k.label, font, sc, 1)[0]
            tx = x1 + (x2 - x1 - ts[0]) // 2
            ty = y1 + (y2 - y1 + ts[1]) // 2
            txt_col = C_HIT_BORDER if k.label in self._hits else C_KEY_TEXT
            cv2.putText(frame, k.label, (tx, ty), font, sc, txt_col, 1, cv2.LINE_AA)

            # Home row dots on F and J
            if k.label in HOME_KEYS:
                dx = (x1 + x2) // 2
                dy = y2 - 5
                cv2.circle(frame, (dx, dy), 2, C_HOME_DOT, -1)

        self._hits.clear()
        self._hovers.clear()
