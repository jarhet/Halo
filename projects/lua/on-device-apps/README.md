# On-Device Lua Apps

Standalone Lua scripts that run directly on the Halo's Lua 5.4 VM, without a host app.

## Available Apps

| Script | Description |
|--------|-------------|
| `clock.lua` | Digital clock on the display |
| `battery.lua` | Battery level monitor |
| `compass.lua` | IMU-based compass heading |

## Upload

Use the VS Code "AR Studio" extension or the brilliant-ble Python package to upload scripts:

```bash
pip install brilliant-ble
# Use the upload API from brilliant-ble
```

## Notes

- The on-device Lua VM is a subset of Lua 5.4 (no `io` or `os` modules)
- All device APIs are under the `frame.*` namespace
- See https://docs.brilliant.xyz/halo/halo-sdk-lua/ for the full API reference
