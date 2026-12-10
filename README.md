# Halo Glasses Projects

Projects built with the [Brilliant Labs Halo](https://brilliant.xyz) smart glasses SDK.

## What is Halo?

Halo is a pair of open-source AI smart glasses by Brilliant Labs (~40g). Key hardware:

- **Display:** OLED micro-display with AR projection
- **Camera:** On-board camera module
- **Microphone:** Audio capture and streaming
- **IMU:** 6-axis motion sensing
- **Input:** Touch/click gestures (single, double, long press)
- **Connectivity:** Bluetooth Low Energy
- **Runtime:** Lua 5.4 VM on-device, Zephyr RTOS firmware

## SDK Overview

The official [`brilliant_sdk`](https://github.com/brilliantlabsAR/brilliant_sdk) monorepo (BSD-3-Clause) provides host-side SDKs in three platforms:

| Platform | Package | Install |
|----------|---------|---------|
| **Python** | `brilliant-sdk` | `pip install brilliant-sdk` |
| **Flutter** | `brilliant_sdk` | `flutter pub add brilliant_sdk` |
| **WebBluetooth** | `brilliant-sdk` | `npm install brilliant-sdk` |

**Architecture:** `brilliant-msg` (message types: sprites, text, audio, IMU, photos, clicks) sits on `brilliant-ble` (BLE transport: connect, scan, MTU-aware splitting, DFU).

**Emulator** (no hardware needed):
```bash
pip install halo-emulator
halo-emulator ./my_app/
```

## Projects

### Python

| Project | Description | Status |
|---------|-------------|--------|
| [`hello-display`](projects/python/hello-display/) | Display text and sprites on the Halo lens | Scaffolded |
| [`camera-capture`](projects/python/camera-capture/) | Capture photos and stream camera feed | Scaffolded |
| [`audio-stream`](projects/python/audio-stream/) | Stream microphone audio to host | Scaffolded |
| [`imu-tracker`](projects/python/imu-tracker/) | Read and visualize IMU motion data | Scaffolded |
| [`ai-assistant`](projects/python/ai-assistant/) | Voice-activated AI assistant via Halo | Scaffolded |
| [`air-keyboard`](projects/python/air-keyboard/) | Type on an invisible keyboard using hand tracking | **Working** |

### Web

| Project | Description | Status |
|---------|-------------|--------|
| [`browser-connect`](projects/web/browser-connect/) | WebBluetooth connection and display demo | Scaffolded |

### Lua (On-Device)

| Project | Description | Status |
|---------|-------------|--------|
| [`on-device-apps`](projects/lua/on-device-apps/) | Standalone Lua apps that run on Halo | Scaffolded |

## Quick Start

```bash
# 1. Set up Python environment
python -m venv .venv
source .venv/bin/activate

# 2. Install the SDK
pip install brilliant-sdk

# 3. Run with the emulator (no glasses needed)
pip install halo-emulator
cd projects/python/hello-display
halo-emulator .

# 4. Or connect to real glasses
python main.py
```

## Resources

- [Official Docs](https://docs.brilliant.xyz/halo/halo/)
- [SDK Repository](https://github.com/brilliantlabsAR/brilliant_sdk)
- [Halo Lua API Reference](https://docs.brilliant.xyz/halo/halo-sdk-lua/)
- [Halo Firmware](https://github.com/brilliantlabsAR/halo-firmware)
- [Brilliant Labs Discord](https://discord.gg/brilliantlabs)
- [Python API Docs (readthedocs)](https://brilliant-ble.readthedocs.io/)
