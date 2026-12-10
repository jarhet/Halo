"""ASL fingerspelling recognizer using MediaPipe hand landmarks.

Classifies static hand poses into ASL letters A-Z plus space (open hand)
and backspace (thumbs down). Uses finger extension patterns, thumb state,
finger spread, and hand orientation.

Hold a sign steady for DWELL_TIME to type the letter.
"""

import time

TIPS = [4, 8, 12, 16, 20]
PIPS = [2, 6, 10, 14, 18]
MCPS = [1, 5, 9, 13, 17]


def _dist(a, b):
    return ((a.x - b.x) ** 2 + (a.y - b.y) ** 2) ** 0.5


class ASLRecognizer:
    DWELL_TIME = 0.7
    COOLDOWN = 0.3

    def __init__(self):
        self.current = None
        self.hold_start = 0.0
        self.last_typed = 0.0
        self.progress = 0.0

    def update(self, hand, hand_size):
        """Feed right-hand landmarks each frame. Returns letter when dwell met."""
        letter = self._classify(hand, hand_size)
        now = time.time()

        if letter != self.current:
            self.current = letter
            self.hold_start = now
            self.progress = 0.0
            return None

        if not letter:
            self.progress = 0.0
            return None

        elapsed = now - self.hold_start
        self.progress = min(1.0, elapsed / self.DWELL_TIME)

        if elapsed >= self.DWELL_TIME and now - self.last_typed > self.COOLDOWN:
            self.last_typed = now
            self.hold_start = now + 999
            return letter

        return None

    def _classify(self, hand, hs):
        curl = [0.0] * 5
        ext = [False] * 5

        for fi in range(1, 5):
            tp = _dist(hand[TIPS[fi]], hand[PIPS[fi]])
            pm = _dist(hand[PIPS[fi]], hand[MCPS[fi]])
            curl[fi] = tp / max(pm, 0.001)
            ext[fi] = curl[fi] > 0.85

        # Thumb: extended if tip is far from index MCP
        thumb_reach = _dist(hand[4], hand[5]) / hs
        ext[0] = thumb_reach > 0.7

        def td(a, b):
            return _dist(hand[a], hand[b]) / hs

        n_ext = sum(ext[1:5])

        t_i = td(4, 8)
        t_m = td(4, 12)
        i_m = td(8, 12)

        # Hand orientation
        wrist = hand[0]
        mid_mcp = hand[9]
        dx = abs(mid_mcp.x - wrist.x)
        dy = abs(mid_mcp.y - wrist.y)
        hand_horiz = dx > dy * 1.2
        hand_down = mid_mcp.y > wrist.y + 0.02

        # --- 4 fingers extended ---
        if n_ext == 4:
            if ext[0]:
                return '_SPC'
            return 'B'

        # --- 3 fingers extended ---
        if n_ext == 3:
            if ext[1] and ext[2] and ext[3] and not ext[4]:
                return 'W'
            if ext[2] and ext[3] and ext[4] and not ext[1]:
                if t_i < 0.5:
                    return 'F'
                return 'F'

        # --- 2 fingers extended ---
        if n_ext == 2:
            if ext[1] and ext[2]:
                if i_m > 0.4:
                    if hand_down:
                        return 'P'
                    if ext[0]:
                        return 'K'
                    return 'V'
                else:
                    if hand_horiz:
                        return 'H'
                    return 'U'
            if ext[0] and ext[1]:
                return 'L'
            if ext[0] and ext[4]:
                return 'Y'

        # --- 1 finger extended ---
        if n_ext == 1:
            if ext[1]:
                if hand_down:
                    return 'Q'
                if hand_horiz:
                    return 'G'
                if t_m < 0.5:
                    return 'D'
                return 'D'
            if ext[4]:
                return 'I'

        # --- 0 fingers extended ---
        if n_ext == 0:
            # Thumbs down = backspace
            if ext[0] and hand[4].y > hand[2].y:
                return '_DEL'

            # X: index hooked
            if 0.5 < curl[1] < 0.85 and all(curl[i] < 0.5 for i in [2, 3, 4]):
                return 'X'

            # C: all semi-curled
            if all(0.45 < curl[i] < 0.9 for i in range(1, 5)):
                return 'C'

            # O: tips clustered near thumb
            if t_i < 0.4 and t_m < 0.5:
                return 'O'

            # E: fingertips touching thumb area
            avg_tip_thumb = (t_i + t_m + td(4, 16) + td(4, 20)) / 4
            if avg_tip_thumb < 0.5:
                return 'E'

            # S: thumb over fingers
            if not ext[0] and thumb_reach < 0.5:
                return 'S'

            return 'A'

        return None
