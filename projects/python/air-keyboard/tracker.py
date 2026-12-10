"""Hand tracking with curl-ratio tap detection.

Uses MediaPipe Tasks API (v1.x) with the hand_landmarker.task model.
Tap detection uses finger curl ratio (tip-PIP distance / PIP-MCP distance)
which works from any camera angle.
"""

import os
import time
import json
import cv2
import mediapipe as mp
from mediapipe.tasks.python.vision import (
    HandLandmarker,
    HandLandmarkerOptions,
    RunningMode,
)
from mediapipe.tasks.python import BaseOptions
from dataclasses import dataclass
from collections import deque

TIPS = [4, 8, 12, 16, 20]
PIPS = [2, 6, 10, 14, 18]
MCPS = [1, 5, 9, 13, 17]
NAMES = ["thumb", "index", "middle", "ring", "pinky"]

MODEL_PATH = os.path.join(os.path.dirname(__file__), "hand_landmarker.task")
CALIBRATION_PATH = os.path.join(os.path.dirname(__file__), "calibration.json")


def _dist2d(a, b):
    return ((a.x - b.x) ** 2 + (a.y - b.y) ** 2) ** 0.5


@dataclass
class TapEvent:
    hand: int
    finger: int
    x: float
    y: float
    handedness: str


@dataclass
class FingerInfo:
    hand: int
    finger: int
    x: float
    y: float
    is_down: bool
    handedness: str


@dataclass
class FingerDebug:
    hand: int
    finger: int
    name: str
    curl: float
    velocity: float
    threshold: float
    is_striking: bool
    handedness: str


class HandTracker:
    def __init__(self, max_hands=2, det_conf=0.7, track_conf=0.6):
        options = HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=MODEL_PATH),
            running_mode=RunningMode.VIDEO,
            num_hands=max_hands,
            min_hand_detection_confidence=det_conf,
            min_hand_presence_confidence=det_conf,
            min_tracking_confidence=track_conf,
        )
        self._landmarker = HandLandmarker.create_from_options(options)
        self._frame_ts = 0

        self.mode = "asl"
        self.air_fingers = [1, 2]
        self.surface_fingers = [0, 1, 2, 3, 4]

        self._air = {}
        self._surf = {}

        self.air_cooldown = 10
        self.surface_cooldown = 10

        # Curl velocity threshold: how fast the finger must curl to register.
        # Lower = more sensitive.  Range: [0.005, 0.08]
        self.surface_threshold = 0.03
        self.impact_ratio = 0.4

        self._landmarks = []
        self._handedness_list = []
        self._debug_data = []

        self._load_calibration()

    def _load_calibration(self):
        if os.path.exists(CALIBRATION_PATH):
            try:
                with open(CALIBRATION_PATH) as f:
                    data = json.load(f)
                self.surface_threshold = data.get("threshold", self.surface_threshold)
            except Exception:
                pass

    def save_calibration(self, threshold):
        self.surface_threshold = threshold
        data = {"threshold": threshold, "timestamp": time.time()}
        with open(CALIBRATION_PATH, "w") as f:
            json.dump(data, f, indent=2)

    @property
    def active_fingers(self):
        return self.surface_fingers if self.mode == "surface" else self.air_fingers

    def process(self, frame_rgb):
        img = mp.Image(image_format=mp.ImageFormat.SRGB, data=frame_rgb)
        result = self._landmarker.detect_for_video(img, timestamp_ms=self._frame_ts)
        self._frame_ts += 33

        self._landmarks = result.hand_landmarks
        self._handedness_list = result.handedness

    def _get_handedness(self, hi):
        if hi < len(self._handedness_list) and self._handedness_list[hi]:
            label = self._handedness_list[hi][0].category_name
            return "Right" if label == "Left" else "Left"
        return "?"

    def _right_hand_index(self):
        """Return the index of the right hand in _landmarks, or None."""
        for hi in range(len(self._landmarks)):
            if self._get_handedness(hi) == "Right":
                return hi
        return None

    def _left_hand_index(self):
        """Return the index of the left hand in _landmarks, or None."""
        for hi in range(len(self._landmarks)):
            if self._get_handedness(hi) == "Left":
                return hi
        return None

    # ── Tap detection ────────────────────────────────────────────

    def detect_taps(self):
        return self._air_taps() if self.mode == "air" else self._surface_taps()

    def _curl_taps(self, states, finger_list, cooldown):
        """Core curl-ratio tap detection used by both modes.

        Tracks the ratio  dist(tip, PIP) / dist(PIP, MCP)  for each finger.
        When extended the ratio is ~1.0-1.5; when curled (tapping) it drops.
        A tap fires when the ratio was dropping fast (strike) and then
        suddenly stops or reverses (impact).
        """
        taps = []
        self._debug_data = []

        if not self._landmarks:
            self._tick_cooldowns(states)
            return taps

        for hi, hand_lm in enumerate(self._landmarks):
            for fi in finger_list:
                k = (hi, fi)
                tip = hand_lm[TIPS[fi]]
                pip_lm = hand_lm[PIPS[fi]]
                mcp_lm = hand_lm[MCPS[fi]]

                tp = _dist2d(tip, pip_lm)
                pm = _dist2d(pip_lm, mcp_lm)
                curl = tp / max(pm, 0.001)

                if k not in states:
                    states[k] = {
                        "cd": 0,
                        "down": False,
                        "hist": deque(maxlen=8),
                    }
                    states[k]["hist"].append(curl)
                    continue

                st = states[k]
                st["hist"].append(curl)

                if st["cd"] > 0:
                    st["cd"] -= 1
                    if st["cd"] < cooldown - 3:
                        st["down"] = False
                    self._debug_data.append(FingerDebug(
                        hi, fi, NAMES[fi], curl, 0.0,
                        self.surface_threshold, False,
                        self._get_handedness(hi),
                    ))
                    continue

                hist = st["hist"]
                if len(hist) < 4:
                    self._debug_data.append(FingerDebug(
                        hi, fi, NAMES[fi], curl, 0.0,
                        self.surface_threshold, False,
                        self._get_handedness(hi),
                    ))
                    continue

                # Velocity of curl ratio (negative = finger curling inward)
                v = [hist[i] - hist[i - 1] for i in range(1, len(hist))]

                curr_v = v[-1]
                prev_v = v[-2]
                if len(v) >= 3:
                    prev_v = (v[-3] + v[-2]) / 2

                # Strike: curl velocity is very negative (fast curl)
                striking = prev_v < -self.surface_threshold
                # Impact: velocity recovered (less negative or reversed)
                impacted = curr_v > prev_v * self.impact_ratio

                st["down"] = prev_v < -self.surface_threshold * 0.3

                self._debug_data.append(FingerDebug(
                    hi, fi, NAMES[fi], curl, prev_v,
                    self.surface_threshold, striking,
                    self._get_handedness(hi),
                ))

                if striking and impacted:
                    taps.append(TapEvent(hi, fi, tip.x, tip.y, self._get_handedness(hi)))
                    st["cd"] = cooldown
                    st["down"] = True

        return taps

    def _surface_taps(self):
        return self._curl_taps(self._surf, self.surface_fingers, self.surface_cooldown)

    def _air_taps(self):
        return self._curl_taps(self._air, self.air_fingers, self.air_cooldown)

    @staticmethod
    def _tick_cooldowns(states):
        for s in states.values():
            if s["cd"] > 0:
                s["cd"] -= 1

    # ── Queries ──────────────────────────────────────────────────

    def get_fingers(self):
        out = []
        sd = self._surf if self.mode == "surface" else self._air
        for hi, hand_lm in enumerate(self._landmarks):
            for fi in self.active_fingers:
                tip = hand_lm[TIPS[fi]]
                k = (hi, fi)
                down = sd.get(k, {}).get("down", False)
                out.append(FingerInfo(hi, fi, tip.x, tip.y, down, self._get_handedness(hi)))
        return out

    def get_index_tip(self):
        """Return (x, y) of the first detected hand's index fingertip."""
        if not self._landmarks:
            return None
        return (self._landmarks[0][TIPS[1]].x, self._landmarks[0][TIPS[1]].y)

    # ── Left hand (mouse control) ─────────────────────────────

    def get_pinch_distance(self):
        """Left hand thumb-index distance normalized by hand size."""
        hi = self._left_hand_index()
        if hi is None:
            return None
        hand = self._landmarks[hi]
        raw = _dist2d(hand[TIPS[0]], hand[TIPS[1]])
        hand_size = max(_dist2d(hand[0], hand[9]), 0.01)
        return raw / hand_size

    def get_palm_center(self):
        """Left hand palm center for mouse cursor."""
        hi = self._left_hand_index()
        if hi is None:
            return None
        hand = self._landmarks[hi]
        idxs = [0, 5, 9, 13, 17]
        return (sum(hand[i].x for i in idxs) / 5,
                sum(hand[i].y for i in idxs) / 5)

    def is_hand_horizontal(self):
        """True when left hand is roughly horizontal (for swipe)."""
        hi = self._left_hand_index()
        if hi is None:
            return False
        hand = self._landmarks[hi]
        wrist = hand[0]
        mid_mcp = hand[9]
        dx = abs(mid_mcp.x - wrist.x)
        dy = abs(mid_mcp.y - wrist.y)
        return dx > dy * 0.5

    # ── Fist detection (any hand) ───────────────────────────

    def _is_hand_fist(self, hi):
        if hi is None or hi >= len(self._landmarks):
            return False
        hand = self._landmarks[hi]

        all_curled = True
        for fi in range(1, 5):
            tp = _dist2d(hand[TIPS[fi]], hand[PIPS[fi]])
            pm = _dist2d(hand[PIPS[fi]], hand[MCPS[fi]])
            if tp / max(pm, 0.001) > 0.4:
                all_curled = False
                break
        if all_curled:
            return True

        palm_x = sum(hand[i].x for i in [0, 5, 9, 13, 17]) / 5
        palm_y = sum(hand[i].y for i in [0, 5, 9, 13, 17]) / 5
        hand_size = max(_dist2d(hand[0], hand[9]), 0.01)
        for fi in range(1, 5):
            tip = hand[TIPS[fi]]
            d = ((tip.x - palm_x) ** 2 + (tip.y - palm_y) ** 2) ** 0.5
            if d / hand_size > 0.4:
                return False
        return True

    def is_fist(self):
        """Left hand fist (for mouse clicks)."""
        return self._is_hand_fist(self._left_hand_index())

    def is_right_fist(self):
        """Right hand fist."""
        return self._is_hand_fist(self._right_hand_index())

    def is_both_fists(self):
        """Both hands detected and both making fists."""
        left = self._left_hand_index()
        right = self._right_hand_index()
        if left is None or right is None:
            return False
        return self._is_hand_fist(left) and self._is_hand_fist(right)

    # ── Right hand (ASL) ────────────────────────────────────

    def get_right_hand(self):
        """Return right hand landmarks for ASL recognition."""
        hi = self._right_hand_index()
        if hi is None:
            return None
        return self._landmarks[hi]

    def get_right_hand_size(self):
        """Right hand wrist-to-middle-MCP distance."""
        hi = self._right_hand_index()
        if hi is None:
            return None
        return max(_dist2d(self._landmarks[hi][0], self._landmarks[hi][9]), 0.01)

    def get_debug(self):
        return list(self._debug_data)

    def get_curl_velocities(self):
        """Return per-frame curl velocity for every tracked finger."""
        states = self._surf if self.mode == "surface" else self._air
        vels = []
        for st in states.values():
            hist = st["hist"]
            if len(hist) >= 2:
                vels.append(hist[-1] - hist[-2])
        return vels

    # ── Drawing ──────────────────────────────────────────────────

    def draw_hands(self, frame):
        h, w = frame.shape[:2]
        connections = [
            (0, 1), (1, 2), (2, 3), (3, 4),
            (0, 5), (5, 6), (6, 7), (7, 8),
            (0, 9), (9, 10), (10, 11), (11, 12),
            (0, 13), (13, 14), (14, 15), (15, 16),
            (0, 17), (17, 18), (18, 19), (19, 20),
            (5, 9), (9, 13), (13, 17),
        ]
        for hand_lm in self._landmarks:
            pts = [(int(lm.x * w), int(lm.y * h)) for lm in hand_lm]
            for a, b in connections:
                cv2.line(frame, pts[a], pts[b], (40, 180, 80), 1, cv2.LINE_AA)
            for px, py in pts:
                cv2.circle(frame, (px, py), 3, (50, 220, 100), -1)

    def draw_fingertips(self, frame):
        h, w = frame.shape[:2]
        for f in self.get_fingers():
            px, py = int(f.x * w), int(f.y * h)
            if f.is_down:
                cv2.circle(frame, (px, py), 12, (0, 60, 255), -1)
                cv2.circle(frame, (px, py), 14, (0, 120, 255), 2)
            else:
                cv2.circle(frame, (px, py), 9, (255, 210, 50), -1)
                cv2.circle(frame, (px, py), 11, (255, 255, 255), 1)

    # ── Sensitivity ──────────────────────────────────────────────

    def sensitivity_up(self):
        self.surface_threshold = max(0.005, self.surface_threshold - 0.003)
        return self.sensitivity_pct()

    def sensitivity_down(self):
        self.surface_threshold = min(0.08, self.surface_threshold + 0.003)
        return self.sensitivity_pct()

    def sensitivity_pct(self):
        # 0.005 = 100% (most sensitive), 0.08 = 0% (least sensitive)
        return int(100 * (1 - (self.surface_threshold - 0.005) / 0.075))

    def close(self):
        self._landmarker.close()
