"""Air Keyboard — Type by tapping on any surface.

The system tracks your hands via webcam and detects finger taps using
curl-ratio analysis.  An invisible QWERTY keyboard auto-positions itself
over your fingers so it works wherever your hands are.

Controls (physical keyboard):
  H  help        C  clear       X  copy to clipboard
  M  toggle mode D  debug overlay  T  training calibration
  I  inject on/off  +/-  sensitivity   Q / Esc  quit
"""

import sys
import time
import argparse
import cv2
import numpy as np
import pyperclip
from collections import deque
from tracker import HandTracker
from keyboard import VirtualKeyboard
import recognizer
from asl import ASLRecognizer


# ── Layout constants ─────────────────────────────────────────────
WIN_W, WIN_H = 1280, 760
TEXT_H = 72
STATUS_H = 30
SIDE_W = 280
CAM_AREA_W = WIN_W - SIDE_W
CAM_AREA_H = WIN_H - TEXT_H - STATUS_H

# Colors (BGR)
BG = (22, 22, 28)
PANEL_BG = (32, 32, 38)
ACCENT = (80, 220, 140)
ACCENT_DIM = (50, 140, 90)
TEXT_WHITE = (230, 230, 235)
TEXT_DIM = (120, 120, 130)
TEXT_WARN = (60, 100, 255)
DIVIDER = (55, 55, 65)


# ── Spell checker (optional) ──────────────────────────────────────
try:
    from spellchecker import SpellChecker
    _spell = SpellChecker()
except ImportError:
    _spell = None


# ── Text buffer ──────────────────────────────────────────────────
class TextBuffer:
    def __init__(self):
        self.text = ""
        self.last_label = ""
        self.last_time = 0.0
        self.total_keys = 0
        self.start_time = time.time()
        self.autocorrect = _spell is not None
        self.last_correction = None
        self.correction_time = 0.0

    def add(self, char, label):
        if char == "\b":
            self.text = self.text[:-1]
        else:
            self.text += char
        self.last_label = label
        self.last_time = time.time()
        self.total_keys += 1

        if char == " " and self.autocorrect and _spell:
            self._try_autocorrect()

    def _try_autocorrect(self):
        stripped = self.text.rstrip()
        if not stripped:
            return
        if " " in stripped:
            prefix, word = stripped.rsplit(" ", 1)
            prefix += " "
        else:
            word = stripped
            prefix = ""

        if not word or not word.isalpha() or len(word) < 2:
            return

        corrected = _spell.correction(word.lower())
        if corrected and corrected != word.lower():
            self.text = prefix + corrected + " "
            self.last_correction = (word, corrected)
            self.correction_time = time.time()

    def clear(self):
        self.text = ""
        self.total_keys = 0
        self.start_time = time.time()

    def copy(self):
        if self.text:
            pyperclip.copy(self.text)
            return True
        return False

    @property
    def wpm(self):
        elapsed = max(time.time() - self.start_time, 1)
        words = len(self.text.split())
        return words / (elapsed / 60)


# ── Training mode ────────────────────────────────────────────────
class TrainingState:
    """Calibrate tap detection by typing on a physical keyboard while
    tapping the desk.  The system records which curl velocity corresponds
    to a real keystroke and sets the threshold accordingly."""

    PROMPT = "the quick brown fox jumps"

    def __init__(self):
        self.active = False
        self.position = 0
        self.samples = []
        self._recent_vels = deque(maxlen=5)

    def start(self):
        self.active = True
        self.position = 0
        self.samples = []
        self._recent_vels.clear()

    def feed_velocities(self, curl_velocities):
        if curl_velocities:
            self._recent_vels.append(curl_velocities)

    def feed_key(self, char):
        if not self.active or self.position >= len(self.PROMPT):
            return False
        expected = self.PROMPT[self.position]
        if char == expected:
            peak = 0
            for frame_vels in self._recent_vels:
                if frame_vels:
                    peak = max(peak, max(abs(v) for v in frame_vels))
            if peak > 0.002:
                self.samples.append(peak)
            self.position += 1
            return True
        return False

    @property
    def is_complete(self):
        return self.position >= len(self.PROMPT)

    def compute_threshold(self):
        if len(self.samples) < 3:
            return None
        vals = sorted(self.samples)
        idx = max(0, len(vals) // 4)
        return max(0.005, min(0.08, vals[idx] * 0.6))


# ── Draw mode state ──────────────────────────────────────────
MODES = ["asl", "surface", "air", "draw"]


class DrawState:
    """Tracks finger trail for letter drawing recognition."""

    MIN_MOVE = 0.015
    PAUSE_TIME = 0.6

    def __init__(self):
        self.trail = []
        self._last_x = None
        self._last_y = None
        self._last_move = 0.0
        self.result = None
        self.result_time = 0.0

    def update(self, x, y):
        """Feed a new fingertip position. Returns True when ready to recognize."""
        now = time.time()

        if self._last_x is not None:
            d = ((x - self._last_x) ** 2 + (y - self._last_y) ** 2) ** 0.5
            if d > self.MIN_MOVE:
                self.trail.append((x, y))
                self._last_move = now
        else:
            self.trail.append((x, y))
            self._last_move = now

        self._last_x = x
        self._last_y = y

        return (len(self.trail) > 10 and
                now - self._last_move > self.PAUSE_TIME)

    def clear(self):
        self.trail.clear()
        self._last_x = None
        self._last_y = None


# ── Mouse mode state ────────────────────────────────────────
def _detect_screen_size():
    try:
        from Quartz import CGDisplayBounds, CGMainDisplayID
        b = CGDisplayBounds(CGMainDisplayID())
        return int(b.size.width), int(b.size.height)
    except Exception:
        pass
    try:
        import pyautogui
        return pyautogui.size()
    except Exception:
        pass
    return 1920, 1080


class MouseState:
    """Relative cursor control — thumb-index distance = gradual speed, fist = click."""

    POS_SMOOTH = 0.4
    GAIN_SMOOTH = 0.25
    DIST_SMOOTH = 0.2
    DEAD_ZONE = 0.0005

    CLICK_MAX = 0.3       # fist < 0.3s = single click
    DBLCLICK_MAX = 1.0    # fist 0.3-1.0s = double click
    DRAG_MIN = 1.5        # fist > 1.5s = drag (fires at 1.5s mark)

    MAX_DIST = 1.2
    MIN_DIST = 0.4
    MAX_GAIN = 10.0
    MIN_GAIN = 0.3

    def __init__(self, screen_w, screen_h):
        self.screen_w = screen_w
        self.screen_h = screen_h
        self.sx = None
        self.sy = None
        self.cursor_x = screen_w / 2
        self.cursor_y = screen_h / 2
        self.mouse_down = False
        self.gain = 1.0
        self.speed_pct = 50
        self._smooth_gain = 1.0
        self._smooth_dist = None
        self._fisting = False
        self._fist_start = 0.0

    def update(self, x, y, pinch_dist):
        """Feed normalized fingertip + pinch distance, return (screen_x, screen_y)."""
        if pinch_dist is not None:
            if self._smooth_dist is None:
                self._smooth_dist = pinch_dist
            self._smooth_dist += self.DIST_SMOOTH * (pinch_dist - self._smooth_dist)

            t = (self._smooth_dist - self.MIN_DIST) / max(self.MAX_DIST - self.MIN_DIST, 0.001)
            t = max(0.0, min(1.0, t))
            raw_gain = self.MIN_GAIN + t * (self.MAX_GAIN - self.MIN_GAIN)
            self._smooth_gain += self.GAIN_SMOOTH * (raw_gain - self._smooth_gain)
            self.gain = self._smooth_gain
            self.speed_pct = int(t * 100)

        if self.sx is None:
            self.sx = x
            self.sy = y
            return int(self.cursor_x), int(self.cursor_y)

        a = self.POS_SMOOTH
        new_sx = a * x + (1 - a) * self.sx
        new_sy = a * y + (1 - a) * self.sy

        dx = new_sx - self.sx
        dy = new_sy - self.sy
        self.sx = new_sx
        self.sy = new_sy

        if (dx * dx + dy * dy) ** 0.5 < self.DEAD_ZONE:
            return int(self.cursor_x), int(self.cursor_y)

        self.cursor_x += dx * self.gain * self.screen_w
        self.cursor_y += dy * self.gain * self.screen_h
        self.cursor_x = max(0, min(self.screen_w - 1, self.cursor_x))
        self.cursor_y = max(0, min(self.screen_h - 1, self.cursor_y))

        return int(self.cursor_x), int(self.cursor_y)

    def check_fist(self, is_fist):
        """Fist hold duration determines action on release:
        < 0.3s = click, 0.3-1.0s = double-click, >1.5s = drag (engages at 1.5s mark)."""
        if not self._fisting:
            if is_fist:
                self._fisting = True
                self._fist_start = time.time()
        else:
            held = time.time() - self._fist_start
            if not is_fist:
                self._fisting = False
                if self.mouse_down:
                    self.mouse_down = False
                    return "up"
                if held < self.CLICK_MAX:
                    return "click"
                if held < self.DBLCLICK_MAX:
                    return "dblclick"
            elif not self.mouse_down and held > self.DRAG_MIN:
                self.mouse_down = True
                return "down"

        return None

    def reset(self):
        self.sx = None
        self.sy = None
        self.cursor_x = self.screen_w / 2
        self.cursor_y = self.screen_h / 2
        was_down = self.mouse_down
        self.mouse_down = False
        self.gain = 1.0
        self.speed_pct = 50
        self._smooth_gain = 1.0
        self._smooth_dist = None
        self._fisting = False
        self._fist_start = 0.0
        return was_down

    def cancel_fist(self):
        """Cancel pending fist click (used when both-fists toggle fires)."""
        self._fisting = False
        self._fist_start = 0.0
        was_down = self.mouse_down
        self.mouse_down = False
        return was_down


# ── Both-fists toggle ──────────────────────────────────────────
class BothFistsToggle:
    """Hold both fists for HOLD_TIME to toggle mouse on/off."""

    HOLD_TIME = 0.6
    COOLDOWN = 1.0

    def __init__(self):
        self.start = None
        self.cooldown_until = 0.0
        self.progress = 0.0

    def update(self, both_fists):
        now = time.time()
        if now < self.cooldown_until:
            self.start = None
            self.progress = 0.0
            return False

        if both_fists:
            if self.start is None:
                self.start = now
            self.progress = min(1.0, (now - self.start) / self.HOLD_TIME)
            if self.progress >= 1.0:
                self.start = None
                self.progress = 0.0
                self.cooldown_until = now + self.COOLDOWN
                return True
        else:
            self.start = None
            self.progress = 0.0

        return False

    def in_cooldown(self):
        return time.time() < self.cooldown_until


# ── Swipe gestures ──────────────────────────────────────────────
class SwipeState:
    """Detect fast hand swipe from palm velocity."""

    VEL_THRESHOLD = 0.025
    MIN_FRAMES = 2
    COOLDOWN = 25

    def __init__(self):
        self.prev_x = None
        self.vel_frames = 0
        self.vel_dir = 0.0
        self.cd = 0
        self.last_dir = None
        self.last_time = 0.0

    def update(self, x, y):
        """Feed palm position. Returns 'left'/'right' on swipe, else None."""
        if self.cd > 0:
            self.cd -= 1
            self.prev_x = x
            return None

        if self.prev_x is None:
            self.prev_x = x
            return None

        dx = x - self.prev_x
        self.prev_x = x

        if abs(dx) > self.VEL_THRESHOLD:
            if self.vel_frames == 0:
                self.vel_dir = 0.0
            self.vel_dir += dx
            self.vel_frames += 1

            if self.vel_frames >= self.MIN_FRAMES:
                direction = "right" if self.vel_dir > 0 else "left"
                self.cd = self.COOLDOWN
                self.vel_frames = 0
                self.last_dir = direction
                self.last_time = time.time()
                return direction
        else:
            self.vel_frames = 0

        return None


import subprocess as _sp


def _do_swipe(direction):
    """Simulate macOS desktop switch via osascript key events."""
    key_codes = {
        "left": 124,   # swipe left = next space (Right Arrow)
        "right": 123,  # swipe right = prev space (Left Arrow)
    }
    code = key_codes.get(direction)
    if code is None:
        return
    try:
        _sp.Popen(["osascript", "-e",
                    f'tell application "System Events" to key code {code}'
                    f' using control down'],
                   stdout=_sp.DEVNULL, stderr=_sp.DEVNULL)
    except Exception:
        pass


# ── Pynput helper ────────────────────────────────────────────────
def make_pynput():
    try:
        from pynput.keyboard import Controller
        return Controller()
    except Exception:
        return None


# ── UI drawing helpers ───────────────────────────────────────────
def put(canvas, text, x, y, scale=0.45, color=TEXT_WHITE, thick=1):
    cv2.putText(canvas, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, color, thick, cv2.LINE_AA)


def draw_text_bar(canvas, buf):
    cv2.rectangle(canvas, (0, 0), (WIN_W, TEXT_H), PANEL_BG, -1)
    cv2.line(canvas, (0, TEXT_H), (WIN_W, TEXT_H), DIVIDER, 1)

    put(canvas, "TYPED", 16, 22, 0.38, TEXT_DIM)

    display = buf.text
    if len(display) > 80:
        display = "..." + display[-77:]
    cursor = "|" if int(time.time() * 2.5) % 2 == 0 else " "
    put(canvas, display + cursor, 16, 54, 0.62, TEXT_WHITE, 2)

    if buf.last_correction and time.time() - buf.correction_time < 2.0:
        orig, fixed = buf.last_correction
        msg = f"{orig} -> {fixed}"
        tw = cv2.getTextSize(msg, cv2.FONT_HERSHEY_SIMPLEX, 0.42, 1)[0][0]
        put(canvas, msg, WIN_W - tw - 20, 22, 0.42, (80, 200, 255))

    if time.time() - buf.last_time < 0.5 and buf.last_label:
        tw = cv2.getTextSize(buf.last_label, cv2.FONT_HERSHEY_SIMPLEX, 0.9, 2)[0][0]
        put(canvas, buf.last_label, WIN_W - tw - 20, 52, 0.9, ACCENT, 2)


def draw_side_panel(canvas, tracker, buf, fps, inject, show_debug):
    px = CAM_AREA_W
    py = TEXT_H
    cv2.rectangle(canvas, (px, py), (WIN_W, WIN_H - STATUS_H), PANEL_BG, -1)
    cv2.line(canvas, (px, py), (px, WIN_H - STATUS_H), DIVIDER, 1)

    x = px + 20
    y = py + 32

    # Mode
    put(canvas, "MODE", x, y, 0.38, TEXT_DIM)
    y += 28
    modes = [("ASL", "asl"), ("Surface", "surface"), ("Air", "air"), ("Draw", "draw")]
    for label, val in modes:
        active = tracker.mode == val
        prefix = "> " if active else "  "
        col = ACCENT if active else TEXT_DIM
        put(canvas, prefix + label, x, y, 0.48, col)
        if active:
            cv2.circle(canvas, (x + 4, y - 5), 4, ACCENT, -1)
        else:
            cv2.circle(canvas, (x + 4, y - 5), 4, TEXT_DIM, 1)
        y += 26
    y += 10

    # Sensitivity
    put(canvas, "SENSITIVITY", x, y, 0.38, TEXT_DIM)
    y += 24
    pct = tracker.sensitivity_pct()
    bar_w = 200
    bar_x = x
    cv2.rectangle(canvas, (bar_x, y - 8), (bar_x + bar_w, y + 4), (50, 50, 55), -1)
    fill = int(bar_w * pct / 100)
    cv2.rectangle(canvas, (bar_x, y - 8), (bar_x + fill, y + 4), ACCENT_DIM, -1)
    put(canvas, f"{pct}%", bar_x + bar_w + 10, y + 2, 0.4, TEXT_WHITE)
    put(canvas, "[+] / [-]", x, y + 22, 0.33, TEXT_DIM)
    y += 44

    # Finger state
    put(canvas, "FINGERS", x, y, 0.38, TEXT_DIM)
    y += 26
    fingers = tracker.get_fingers()
    left_states = [False] * 5
    right_states = [False] * 5
    has_left = has_right = False
    for f in fingers:
        if f.handedness == "Left":
            has_left = True
            if f.finger < 5:
                left_states[f.finger] = f.is_down
        elif f.handedness == "Right":
            has_right = True
            if f.finger < 5:
                right_states[f.finger] = f.is_down

    for label, states, present in [("L", left_states, has_left), ("R", right_states, has_right)]:
        put(canvas, label + ":", x, y, 0.42, TEXT_DIM if not present else TEXT_WHITE)
        for i, down in enumerate(states):
            cx = x + 36 + i * 28
            cy = y - 5
            if not present:
                cv2.circle(canvas, (cx, cy), 7, (50, 50, 55), 1)
            elif down:
                cv2.circle(canvas, (cx, cy), 8, (0, 60, 255), -1)
                cv2.circle(canvas, (cx, cy), 9, (0, 120, 255), 1)
            else:
                cv2.circle(canvas, (cx, cy), 7, ACCENT_DIM, -1)
                cv2.circle(canvas, (cx, cy), 8, ACCENT, 1)
            names = ["T", "I", "M", "R", "P"]
            put(canvas, names[i], cx - 4, cy + 22, 0.28, TEXT_DIM)
        y += 48
    y += 6

    # Stats
    cv2.line(canvas, (x, y - 8), (px + SIDE_W - 20, y - 8), DIVIDER, 1)
    y += 12
    put(canvas, "STATS", x, y, 0.38, TEXT_DIM)
    y += 28
    put(canvas, "FPS", x, y, 0.4, TEXT_DIM)
    put(canvas, f"{fps:.0f}", x + 80, y, 0.4, TEXT_WHITE)
    y += 22
    put(canvas, "WPM", x, y, 0.4, TEXT_DIM)
    put(canvas, f"{buf.wpm:.1f}", x + 80, y, 0.4, TEXT_WHITE)
    y += 22
    put(canvas, "Keys", x, y, 0.4, TEXT_DIM)
    put(canvas, f"{buf.total_keys}", x + 80, y, 0.4, TEXT_WHITE)
    y += 22
    put(canvas, "Chars", x, y, 0.4, TEXT_DIM)
    put(canvas, f"{len(buf.text)}", x + 80, y, 0.4, TEXT_WHITE)
    y += 32

    # Controls
    cv2.line(canvas, (x, y - 8), (px + SIDE_W - 20, y - 8), DIVIDER, 1)
    y += 12
    put(canvas, "CONTROLS", x, y, 0.38, TEXT_DIM)
    y += 26
    controls = [
        ("[M] Mode", "[C] Clear"),
        ("[D] Debug", "[X] Copy"),
        ("[T] Train", "[I] Inject"),
        ("[A] AutoCorr", "[H] Help"),
        ("", "[Q] Quit"),
    ]
    for left, right in controls:
        put(canvas, left, x, y, 0.36, TEXT_DIM)
        put(canvas, right, x + 110, y, 0.36, TEXT_DIM)
        y += 20

    # Status indicators
    y += 12
    if show_debug:
        put(canvas, "DEBUG: ON", x, y, 0.42, (60, 220, 220))
        y += 22
    if buf.autocorrect:
        put(canvas, "AUTOCORRECT: ON", x, y, 0.42, (80, 200, 255))
    else:
        put(canvas, "AUTOCORRECT: OFF", x, y, 0.42, TEXT_DIM)
    y += 22
    if inject:
        put(canvas, "INJECT: ON", x, y, 0.42, (60, 220, 120))
    else:
        put(canvas, "INJECT: OFF", x, y, 0.42, TEXT_DIM)


def draw_status_bar(canvas, tracker, fps, inject):
    y = WIN_H - STATUS_H
    cv2.rectangle(canvas, (0, y), (WIN_W, WIN_H), (28, 28, 34), -1)
    cv2.line(canvas, (0, y), (WIN_W, y), DIVIDER, 1)

    mode_label = tracker.mode.upper()
    inject_label = "INJECT ON" if inject else "INJECT OFF"
    sens = tracker.sensitivity_pct()

    status = f"  {mode_label} MODE  |  {inject_label}  |  Sensitivity: {sens}%  |  FPS: {fps:.0f}"
    put(canvas, status, 8, y + 20, 0.38, TEXT_DIM)
    put(canvas, "Press H for help", WIN_W - 170, y + 20, 0.36, ACCENT_DIM)


def draw_debug(canvas, debug_data, cam_x, cam_y, cam_w, cam_h):
    """Draw per-finger curl velocity bars over the camera area."""
    if not debug_data:
        return

    panel_h = 110
    py = cam_y + cam_h - panel_h

    overlay = canvas.copy()
    cv2.rectangle(overlay, (cam_x, py), (cam_x + cam_w, py + panel_h), (15, 15, 20), -1)
    cv2.addWeighted(overlay, 0.75, canvas, 0.25, 0, canvas)

    put(canvas, "CURL VELOCITY — bar must reach red line to register a tap",
        cam_x + 10, py + 14, 0.33, TEXT_DIM)

    left = sorted([d for d in debug_data if d.handedness == "Left"], key=lambda d: d.finger)
    right = sorted([d for d in debug_data if d.handedness == "Right"], key=lambda d: d.finger)

    bar_w = 14
    max_v = 0.12
    bar_max_h = 60

    for group, label, sx in [(left, "LEFT", cam_x + 20), (right, "RIGHT", cam_x + cam_w // 2 + 20)]:
        if not group:
            continue
        put(canvas, label, sx, py + 32, 0.35, TEXT_DIM)

        for i, fd in enumerate(group):
            bx = sx + 50 + i * (bar_w + 12)
            base_y = py + 90

            v_abs = min(abs(fd.velocity), max_v)
            bh = int((v_abs / max_v) * bar_max_h)

            if fd.is_striking:
                col = (0, 60, 255)
            elif abs(fd.velocity) > fd.threshold * 0.5:
                col = (0, 200, 255)
            else:
                col = (80, 180, 80)

            if bh > 0:
                cv2.rectangle(canvas, (bx, base_y - bh), (bx + bar_w, base_y), col, -1)

            # Threshold marker
            th_h = int((fd.threshold / max_v) * bar_max_h)
            cv2.line(canvas, (bx - 3, base_y - th_h), (bx + bar_w + 3, base_y - th_h),
                     (60, 60, 220), 1)

            put(canvas, fd.name[0].upper(), bx + 1, base_y + 14, 0.3, TEXT_DIM)


def draw_training(canvas, training):
    """Draw training mode overlay."""
    bw, bh = 540, 220
    bx = (WIN_W - bw) // 2
    by = (WIN_H - bh) // 2

    overlay = canvas.copy()
    cv2.rectangle(overlay, (bx, by), (bx + bw, by + bh), (20, 20, 25), -1)
    cv2.addWeighted(overlay, 0.95, canvas, 0.05, 0, canvas)
    cv2.rectangle(canvas, (bx, by), (bx + bw, by + bh), ACCENT_DIM, 2)

    x = bx + 30
    y = by + 40

    put(canvas, "TRAINING MODE", x, y, 0.6, ACCENT, 2)
    y += 32
    put(canvas, "Type each letter on your keyboard while tapping the desk:", x, y, 0.4, TEXT_WHITE)
    y += 42

    prompt = training.PROMPT
    pos = training.position
    done_text = prompt[:pos]
    remaining = prompt[pos:]

    if done_text:
        put(canvas, done_text, x, y, 0.58, (80, 220, 100), 2)
    done_w = cv2.getTextSize(done_text, cv2.FONT_HERSHEY_SIMPLEX, 0.58, 2)[0][0] if done_text else 0
    if remaining:
        put(canvas, remaining, x + done_w, y, 0.58, TEXT_WHITE, 1)

    y += 40
    put(canvas, f"Taps captured: {len(training.samples)} / {len(prompt)}", x, y, 0.42, TEXT_DIM)
    y += 30
    put(canvas, "Press ESC to cancel", x, y, 0.36, TEXT_DIM)


def draw_trail(frame, trail):
    """Draw the finger trail on the camera feed."""
    h, w = frame.shape[:2]
    if len(trail) < 2:
        return
    pts = [(int(x * w), int(y * h)) for x, y in trail]
    for i in range(1, len(pts)):
        thickness = max(2, min(5, i * 5 // len(pts) + 2))
        cv2.line(frame, pts[i - 1], pts[i], (0, 255, 255), thickness, cv2.LINE_AA)
    # Bright dot at the latest point
    cv2.circle(frame, pts[-1], 8, (0, 255, 255), -1)
    cv2.circle(frame, pts[-1], 10, (255, 255, 255), 2)


def draw_recognition(canvas, draw_state, cam_x, cam_y, cam_w, cam_h):
    """Show recognition result and drawing instructions."""
    # Show result for 1.5 seconds after recognition
    if draw_state.result and time.time() - draw_state.result_time < 1.5:
        letter, score = draw_state.result
        if letter:
            display = "SPACE" if letter == "_SPC" else ("DEL" if letter == "_DEL" else letter)
            put(canvas, display, cam_x + cam_w // 2 - 30, cam_y + 70, 2.0, ACCENT, 4)
            put(canvas, f"{score:.0%}", cam_x + cam_w // 2 + 50, cam_y + 70, 0.5, TEXT_DIM)
        else:
            put(canvas, "?", cam_x + cam_w // 2 - 15, cam_y + 70, 2.0, TEXT_WARN, 4)

    # Prompt when idle
    if not draw_state.trail and (not draw_state.result or
                                  time.time() - draw_state.result_time > 1.5):
        put(canvas, "Draw a letter with your index finger",
            cam_x + cam_w // 4, cam_y + cam_h // 2, 0.55, TEXT_DIM, 1)
        put(canvas, "Horizontal line = space  |  Swipe left = backspace",
            cam_x + cam_w // 4 - 40, cam_y + cam_h // 2 + 30, 0.35, TEXT_DIM)


def draw_help(canvas):
    overlay = canvas.copy()
    margin = 60
    cv2.rectangle(overlay, (margin, margin), (WIN_W - margin, WIN_H - margin), (20, 20, 25), -1)
    cv2.addWeighted(overlay, 0.95, canvas, 0.05, 0, canvas)
    cv2.rectangle(canvas, (margin, margin), (WIN_W - margin, WIN_H - margin), ACCENT_DIM, 2)

    x = margin + 40
    y = margin + 50

    sections = [
        ("AIR KEYBOARD", 0.7, ACCENT, 2),
        ("", 0, BG, 1),
        ("HOW IT WORKS", 0.5, ACCENT, 1),
        ("Put your hands on the desk in front of your laptop camera.", 0.42, TEXT_WHITE, 1),
        ("Tap your fingers to type. An invisible keyboard auto-tracks", 0.42, TEXT_WHITE, 1),
        ("your hand positions and maps taps to QWERTY keys.", 0.42, TEXT_WHITE, 1),
        ("", 0, BG, 1),
        ("TRAINING (recommended first step)", 0.5, ACCENT, 1),
        ("Press T to enter training mode. A phrase appears on screen.", 0.42, TEXT_WHITE, 1),
        ("Type each letter on your PHYSICAL keyboard while also tapping", 0.42, TEXT_WHITE, 1),
        ("the desk. This teaches the system your personal tap strength.", 0.42, TEXT_WHITE, 1),
        ("", 0, BG, 1),
        ("AIR MODE", 0.5, ACCENT, 1),
        ("Hold hands up, palms facing camera. Curl a finger to type.", 0.42, TEXT_WHITE, 1),
        ("", 0, BG, 1),
        ("DRAW MODE", 0.5, ACCENT, 1),
        ("Trace letters in the air with your index finger.", 0.42, TEXT_WHITE, 1),
        ("Pause to submit. Horizontal line = space. Swipe left = backspace.", 0.42, TEXT_WHITE, 1),
        ("", 0, BG, 1),
        ("MOUSE MODE", 0.5, ACCENT, 1),
        ("Point your index finger to move the cursor.", 0.42, TEXT_WHITE, 1),
        ("Pinch thumb + index to click.", 0.42, TEXT_WHITE, 1),
        ("", 0, BG, 1),
        ("TIPS", 0.5, ACCENT, 1),
        ("- Press D to show the debug overlay (see what the detector sees)", 0.42, TEXT_WHITE, 1),
        ("- Use +/- to adjust sensitivity if taps don't register", 0.42, TEXT_WHITE, 1),
        ("- Keep hands in the camera frame while typing", 0.42, TEXT_WHITE, 1),
        ("- Good even lighting helps tracking accuracy", 0.42, TEXT_WHITE, 1),
        ("- Press X to copy typed text to clipboard", 0.42, TEXT_WHITE, 1),
        ("- Press I to inject keystrokes into other apps (needs permissions)", 0.42, TEXT_WHITE, 1),
        ("", 0, BG, 1),
        ("Press H to close this help", 0.42, TEXT_DIM, 1),
    ]

    for text, scale, color, thick in sections:
        if not text:
            y += 12
            continue
        put(canvas, text, x, y, scale, color, thick)
        y += int(28 * scale / 0.42) + 4


# ── Main ─────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="Air Keyboard")
    parser.add_argument("--camera", "-c", type=int, default=0,
                        help="Camera index (default 0)")
    args = parser.parse_args()

    cap = cv2.VideoCapture(args.camera)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 960)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    if not cap.isOpened():
        print(f"ERROR: Cannot open camera {args.camera}")
        sys.exit(1)

    ret, _ = cap.read()
    if not ret:
        print(f"ERROR: Camera opened but cannot read frames.")
        sys.exit(1)

    tracker = HandTracker(max_hands=2)
    keyboard = VirtualKeyboard()
    buf = TextBuffer()
    training = TrainingState()
    draw_state = DrawState()
    pynput_kb = None
    inject = False

    # Mouse mode
    mouse_ctrl = None
    mouse_button = None
    try:
        from pynput.mouse import Controller as MouseController, Button as MouseButton
        mouse_ctrl = MouseController()
        mouse_button = MouseButton
    except Exception:
        pass
    screen_w, screen_h = _detect_screen_size()
    mouse_state = MouseState(screen_w, screen_h)
    swipe_state = SwipeState()
    asl = ASLRecognizer()
    both_fists_toggle = BothFistsToggle()
    mouse_enabled = True
    print(f"Screen: {screen_w}x{screen_h}")
    show_help = True
    show_debug = False
    fps = 0.0
    t_prev = time.time()

    # Smoothed keyboard bounds (EMA)
    kb_bounds = None
    KB_ALPHA = 0.12

    canvas = np.zeros((WIN_H, WIN_W, 3), dtype=np.uint8)
    cv2.namedWindow("Air Keyboard")

    print("Air Keyboard started — press H for help, T to train, D for debug, Q to quit.")

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        frame = cv2.flip(frame, 1)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        # ── Hand tracking ──
        tracker.process(rgb)

        # ── Both-fists toggle (always checked) ──
        both_fists = tracker.is_both_fists()
        if both_fists_toggle.update(both_fists):
            mouse_enabled = not mouse_enabled
            was_down = mouse_state.cancel_fist()
            if was_down and mouse_ctrl:
                mouse_ctrl.release(mouse_button.left)
            print(f"Mouse {'ON' if mouse_enabled else 'OFF'} (both-fists toggle)")

        if tracker.mode == "asl":
            # ── Right hand: ASL recognition ──
            if not both_fists and not both_fists_toggle.in_cooldown():
                right_hand = tracker.get_right_hand()
                right_hs = tracker.get_right_hand_size()
                if right_hand and right_hs:
                    typed = asl.update(right_hand, right_hs)
                    if typed:
                        if typed == '_SPC':
                            buf.add(" ", "SPACE")
                        elif typed == '_DEL':
                            buf.add("\b", "DEL")
                        else:
                            buf.add(typed.lower(), typed)
                            print(f"ASL: {typed}")

            # ── Left hand: mouse control ──
            if mouse_enabled and not both_fists:
                palm = tracker.get_palm_center()
                pinch_dist = tracker.get_pinch_distance()
                left_fist = tracker.is_fist()

                swipe_ready = tracker.is_hand_horizontal()
                if swipe_ready and palm:
                    swipe_dir = swipe_state.update(palm[0], palm[1])
                else:
                    if palm:
                        swipe_state.prev_x = palm[0]
                    swipe_state.vel_frames = 0
                    swipe_dir = None
                swiping = swipe_state.vel_frames > 0

                if swipe_dir:
                    _do_swipe(swipe_dir)
                    mouse_state.sx = None
                    print(f"Swipe: {swipe_dir}")
                elif not swiping and palm:
                    px, py = mouse_state.update(palm[0], palm[1], pinch_dist)
                    if mouse_ctrl:
                        mouse_ctrl.position = (px, py)

                    action = mouse_state.check_fist(left_fist)
                    if action == "click" and mouse_ctrl:
                        mouse_ctrl.press(mouse_button.left)
                        mouse_ctrl.release(mouse_button.left)
                    elif action == "dblclick" and mouse_ctrl:
                        mouse_ctrl.press(mouse_button.left)
                        mouse_ctrl.release(mouse_button.left)
                        mouse_ctrl.press(mouse_button.left)
                        mouse_ctrl.release(mouse_button.left)
                    elif action == "down" and mouse_ctrl:
                        mouse_ctrl.press(mouse_button.left)
                    elif action == "up" and mouse_ctrl:
                        mouse_ctrl.release(mouse_button.left)
                elif not palm and mouse_state.mouse_down:
                    mouse_state.mouse_down = False
                    if mouse_ctrl:
                        mouse_ctrl.release(mouse_button.left)

            tracker.draw_hands(frame)

            h, w = frame.shape[:2]
            # ASL overlay on camera
            det = asl.current
            if det and not both_fists:
                display = det if not det.startswith('_') else {'_SPC': 'SPC', '_DEL': 'DEL'}.get(det, det)
                cv2.putText(frame, display, (w // 2 - 30, 50),
                            cv2.FONT_HERSHEY_SIMPLEX, 1.5, (80, 220, 140), 3)
                if asl.progress > 0.05:
                    bar_w = int(asl.progress * 120)
                    cv2.rectangle(frame, (w // 2 - 60, 60), (w // 2 - 60 + bar_w, 70),
                                  (0, 200, 255), -1)

            # Mouse overlay on camera
            if mouse_enabled:
                palm = tracker.get_palm_center()
                if palm:
                    px, py = int(palm[0] * w), int(palm[1] * h)
                    size = 12 + int(mouse_state.speed_pct * 0.18)
                    cv2.drawMarker(frame, (px, py), (0, 255, 255),
                                   cv2.MARKER_CROSS, size, 2)
                    if mouse_state._fisting:
                        cv2.circle(frame, (px, py), 25, (0, 60, 255), 3)
                    if mouse_state.mouse_down:
                        cv2.circle(frame, (px, py), 30, (0, 0, 255), 3)

            # Both-fists progress
            if both_fists_toggle.progress > 0.05:
                bar_w = int(both_fists_toggle.progress * 100)
                cv2.rectangle(frame, (10, h - 30), (10 + bar_w, h - 20),
                              (0, 200, 255), -1)
                cv2.putText(frame, "TOGGLE", (10, h - 35),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 200, 255), 1)

            # Mouse status
            ms_label = "MOUSE: ON" if mouse_enabled else "MOUSE: OFF"
            ms_col = (0, 255, 100) if mouse_enabled else (100, 100, 120)
            cv2.putText(frame, ms_label, (10, 25),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, ms_col, 1)

        elif tracker.mode == "draw":
            tip = tracker.get_index_tip()
            if tip:
                should_recognize = draw_state.update(tip[0], tip[1])
                if should_recognize:
                    top = recognizer.recognize_top(draw_state.trail, 5)
                    if top:
                        print(f"Draw: {len(draw_state.trail)} pts | "
                              + " ".join(f"{n}={s:.2f}" for n, s in top))
                    letter, score = recognizer.recognize(draw_state.trail)
                    draw_state.result = (letter, score)
                    draw_state.result_time = time.time()
                    if letter:
                        if letter == "_SPC":
                            buf.add(" ", "SPACE")
                        elif letter == "_DEL":
                            buf.add("\b", "DEL")
                        else:
                            buf.add(letter.lower(), letter)
                    draw_state.clear()

            tracker.draw_hands(frame)
            draw_trail(frame, draw_state.trail)

        else:
            # Surface / Air mode: tap detection
            taps = tracker.detect_taps()

            # Auto-position invisible keyboard over hands
            fingers = tracker.get_fingers()
            if len(fingers) >= 4:
                xs = [f.x for f in fingers]
                ys = [f.y for f in fingers]
                pad_x, pad_y = 0.05, 0.04
                new_b = (min(xs) - pad_x, min(ys) - pad_y,
                         max(xs) + pad_x, max(ys) + pad_y)
                if kb_bounds is None:
                    kb_bounds = new_b
                else:
                    a = KB_ALPHA
                    kb_bounds = tuple(a * n + (1 - a) * o
                                      for n, o in zip(new_b, kb_bounds))
                keyboard.set_bounds(*kb_bounds)

            # Feed training mode
            if training.active:
                training.feed_velocities(tracker.get_curl_velocities())

            # Process taps → map to keys
            for tap in taps:
                key = keyboard.key_at(tap.x, tap.y)
                if key:
                    buf.add(key.char, key.label)
                    if inject and pynput_kb:
                        try:
                            if key.char == "\b":
                                from pynput.keyboard import Key as PK
                                pynput_kb.press(PK.backspace)
                                pynput_kb.release(PK.backspace)
                            else:
                                pynput_kb.type(key.char)
                        except Exception:
                            pass

            tracker.draw_hands(frame)
            tracker.draw_fingertips(frame)

        # Resize camera to fit canvas area
        cam_h, cam_w = frame.shape[:2]
        scale = min(CAM_AREA_W / cam_w, CAM_AREA_H / cam_h)
        disp_w = int(cam_w * scale)
        disp_h = int(cam_h * scale)
        cam_resized = cv2.resize(frame, (disp_w, disp_h))

        # ── Composite canvas ──
        canvas[:] = BG

        cx = (CAM_AREA_W - disp_w) // 2
        cy = TEXT_H + (CAM_AREA_H - disp_h) // 2
        canvas[cy : cy + disp_h, cx : cx + disp_w] = cam_resized

        # UI panels
        draw_text_bar(canvas, buf)
        draw_side_panel(canvas, tracker, buf, fps, inject, show_debug)
        draw_status_bar(canvas, tracker, fps, inject)

        # Overlays
        if tracker.mode == "asl":
            det = asl.current
            if det:
                display = det if not det.startswith('_') else {'_SPC': 'SPC', '_DEL': 'DEL'}.get(det, det)
                put(canvas, display, cx + disp_w // 2 - 20, cy + 50, 1.8, ACCENT, 3)
                if asl.progress > 0.05:
                    bar_w = int(asl.progress * 120)
                    cv2.rectangle(canvas, (cx + disp_w // 2 - 60, cy + 60),
                                  (cx + disp_w // 2 - 60 + bar_w, cy + 68),
                                  (0, 200, 255), -1)
            if mouse_enabled:
                if mouse_state.mouse_down:
                    put(canvas, "DRAG", cx + 10, cy + 30, 0.6, (0, 60, 255), 2)
                elif mouse_state._fisting:
                    held = time.time() - mouse_state._fist_start
                    put(canvas, f"L-FIST {held:.1f}s", cx + 10, cy + 30, 0.5, (0, 180, 255))
                else:
                    put(canvas, f"SPEED {mouse_state.speed_pct}%", cx + 10, cy + 30, 0.5, ACCENT)
            ms_label = "MOUSE: ON" if mouse_enabled else "MOUSE: OFF"
            ms_col = (0, 255, 100) if mouse_enabled else TEXT_DIM
            put(canvas, ms_label, cx + 10, cy + disp_h - 15, 0.4, ms_col)

        if tracker.mode == "draw":
            draw_recognition(canvas, draw_state, cx, cy, disp_w, disp_h)

        if show_debug and tracker.mode not in ("draw", "asl"):
            draw_debug(canvas, tracker.get_debug(), cx, cy, disp_w, disp_h)

        if training.active:
            draw_training(canvas, training)

        if show_help:
            draw_help(canvas)

        # FPS
        now = time.time()
        dt = now - t_prev
        fps = 0.9 * fps + 0.1 / max(dt, 0.001)
        t_prev = now

        cv2.imshow("Air Keyboard", canvas)

        # ── Key handling ──
        k = cv2.waitKey(1) & 0xFF

        if training.active:
            if k == 27:
                training.active = False
                print("Training cancelled.")
            elif 32 <= k < 127:
                training.feed_key(chr(k))
                if training.is_complete:
                    threshold = training.compute_threshold()
                    if threshold:
                        tracker.save_calibration(threshold)
                        pct = tracker.sensitivity_pct()
                        print(f"Calibrated! Threshold: {threshold:.4f} (sensitivity {pct}%)")
                    else:
                        print("Not enough tap data captured. Try again with firmer taps.")
                    training.active = False
        elif k == ord("q"):
            break
        elif k == 27:
            break
        elif k == ord("h"):
            show_help = not show_help
        elif k == ord("c"):
            buf.clear()
        elif k == ord("x"):
            if buf.copy():
                print(f"Copied: {buf.text[:60]}...")
        elif k == ord("m"):
            idx = MODES.index(tracker.mode) if tracker.mode in MODES else 0
            tracker.mode = MODES[(idx + 1) % len(MODES)]
            draw_state.clear()
            draw_state.result = None
            was_down = mouse_state.reset()
            if was_down and mouse_ctrl:
                mouse_ctrl.release(mouse_button.left)
            print(f"Mode: {tracker.mode}")
        elif k == ord("i"):
            inject = not inject
            if inject and not pynput_kb:
                pynput_kb = make_pynput()
                if not pynput_kb:
                    print("pynput unavailable — grant accessibility permissions.")
                    inject = False
            print(f"Inject: {'ON' if inject else 'OFF'}")
        elif k == ord("a"):
            buf.autocorrect = not buf.autocorrect
            print(f"Autocorrect: {'ON' if buf.autocorrect else 'OFF'}")
        elif k == ord("d"):
            show_debug = not show_debug
            print(f"Debug overlay: {'ON' if show_debug else 'OFF'}")
        elif k == ord("t"):
            training.start()
            print("Training: type the shown text while tapping the desk.")
        elif k in (ord("+"), ord("=")):
            pct = tracker.sensitivity_up()
            print(f"Sensitivity: {pct}%")
        elif k == ord("-"):
            pct = tracker.sensitivity_down()
            print(f"Sensitivity: {pct}%")

    cap.release()
    cv2.destroyAllWindows()

    if buf.text:
        print(f"\nFinal text: {buf.text}")
        buf.copy()
        print("(Copied to clipboard)")


if __name__ == "__main__":
    main()
