# Halo SDK Research Notes

## Official SDK

**Repository:** https://github.com/brilliantlabsAR/brilliant_sdk
**License:** BSD-3-Clause
**Last checked:** 2026-12-06

### Package Architecture

```
brilliant-sdk (meta-package)
├── brilliant-msg   — Rich message types (sprites, text, audio, IMU, photos, clicks)
│                     Each type has a matching .lua script for the device side
└── brilliant-ble   — BLE transport (connect, scan, MTU-aware packet splitting, DFU)
                      Uses `bleak` for Python Bluetooth
```

### Platform Support

- **Python** — `pip install brilliant-sdk` (PyPI)
- **Flutter** — `flutter pub add brilliant_sdk` (pub.dev)
- **WebBluetooth** — `npm install brilliant-sdk` (npm)

### Device-Side Runtime

- Lua 5.4 VM (subset — no `io` or `os` modules)
- Firmware: Zephyr RTOS (`halo-firmware` repo, Apache-2.0)
- VS Code extension "AR Studio" for Lua development and uploading

### Key Device APIs (Lua `frame.*`)

| Module | Functions | Notes |
|--------|-----------|-------|
| `display` | `text()`, `bitmap()`, `show()`, `assign_color()`, `set_brightness()`, `power_save()` | 16-color palette |
| `camera` | `capture()`, `image_ready()`, `read()`, `read_raw()`, `auto()`, `set_exposure()`, `set_gain()` | |
| `microphone` | `start()`, `stop()`, `read()` | 8000 or 16000 Hz |
| `imu` | `direction()`, `tap_callback()`, `raw()` | 6-axis |
| `bluetooth` | `address()`, `receive_callback()`, `max_length()`, `send()` | BLE comms |
| `file` | `open()`, `remove()`, `rename()`, `listdir()`, `mkdir()` | On-device storage |
| `compression` | `decompress()`, `process_function()` | LZ4 only |
| `time` | `utc()`, `zone()`, `date()` | |
| `system` | `battery_level()`, `sleep()`, `update()`, `stay_awake()` | Plus HW/FW version constants |

### Halo-Specific Features (vs Frame)

- Click events: single, double, long press
- Audio activity detection

### Emulator

```bash
pip install halo-emulator
halo-emulator ./my_app/   # Starts REPL + display window
```

Runs device-side Lua in a firmware-faithful emulator. Limitations per community notes:
- Does not replicate BLE pairing, radio timing, memory limits, or real audio
- Good for display/logic testing, not for BLE or audio validation

## Community Projects

| Project | Author | Description |
|---------|--------|-------------|
| [halo-engine](https://github.com/jgardet/halo-engine) | jgardet | Host-device runtime SDK — graphics, streaming, BLE transport |
| [halo-sim](https://github.com/greensharp-srl/halo-sim) | greensharp-srl | Unofficial phone-backed simulator |
| [BrilliantKit](https://github.com/justintormey/BrilliantKit) | justintormey | Swift package for iPhone apps (unofficial) |

## Resources

- Docs: https://docs.brilliant.xyz/halo/halo/
- Lua API: https://docs.brilliant.xyz/halo/halo-sdk-lua/
- Python API (readthedocs): https://brilliant-ble.readthedocs.io/
- WebBluetooth TypeDoc: https://brilliantlabsar.github.io/brilliant_sdk/
- Firmware: https://github.com/brilliantlabsAR/halo-firmware
- Discord: https://discord.gg/brilliantlabs
