#!/usr/bin/env bash
set -euo pipefail

echo "=== Air Keyboard Setup ==="

pip3 install mediapipe opencv-python numpy pynput pyperclip pyspellchecker

# Download hand landmark model if missing
MODEL="hand_landmarker.task"
if [ ! -f "$MODEL" ]; then
    echo "Downloading hand landmark model..."
    curl -L -o "$MODEL" \
        "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task"
    echo "Model downloaded."
else
    echo "Model already present."
fi

echo ""
echo "=== Setup complete ==="
echo "Run: python3 main.py"
