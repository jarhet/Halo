# Air Keyboard

Type on any surface using hand tracking — the system watches your hands via webcam and detects finger taps.

## How It Works

Put your hands on the desk in front of your laptop camera. An invisible QWERTY keyboard automatically tracks your hand positions. Tap your fingers to type — the system detects which finger curled (using camera-angle-independent curl ratio analysis) and maps it to the corresponding key.

**No visible keyboard overlay** — the system figures out the layout from where your fingers are.

## Setup

```bash
cd projects/python/air-keyboard
./setup.sh        # installs deps + downloads ML model
python3 main.py
```

Or manually:
```bash
pip3 install mediapipe opencv-python numpy pynput pyperclip
curl -L -o hand_landmarker.task \
  "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task"
python3 main.py
```

## Training (Recommended)

Press **T** to enter training mode. A phrase appears on screen. Type each letter on your **physical keyboard** while also tapping the desk. This teaches the system your personal tap strength and saves the calibration for future sessions.

## Controls

| Key | Action |
|-----|--------|
| `T` | Training / calibration mode |
| `D` | Toggle debug overlay (see finger velocity bars) |
| `M` | Toggle Surface / Air mode |
| `H` | Toggle help overlay |
| `C` | Clear typed text |
| `X` | Copy text to clipboard |
| `I` | Toggle OS keystroke injection |
| `+` | Increase sensitivity |
| `-` | Decrease sensitivity |
| `Q` / `Esc` | Quit |

## Modes

**Surface (default):** Hands flat on desk, tap fingers to type. All 10 fingers tracked.

**Air:** Hands raised, palms facing camera. Curl a finger to press a key. Index + middle fingers tracked.

## Debug Overlay

Press **D** to see per-finger velocity bars. Each bar shows how much a finger curled that frame. The red line is the threshold — the bar must reach it to register a tap. This helps you understand why taps aren't registering and tune sensitivity.

## Architecture

```
main.py         → UI, camera loop, auto-keyboard positioning, training mode
tracker.py      → MediaPipe hand tracking + curl-ratio tap detection
keyboard.py     → QWERTY layout and hit testing (used internally, not drawn)
hand_landmarker.task  → MediaPipe model (downloaded at setup)
calibration.json      → Saved training data (auto-generated)
```

## Tips

- **Train first** — press T and type the phrase while tapping. This calibrates detection to your tap style.
- **Debug overlay** — press D to see what the detector sees. If bars don't reach the red line, increase sensitivity with +.
- **Lighting** — even, front-facing light helps MediaPipe track reliably.
- **Inject mode** — sends keystrokes to whatever app is focused. On macOS, grant accessibility permissions first.
