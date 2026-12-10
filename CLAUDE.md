# Halo Glasses Projects

## Project overview
A collection of projects built with the Brilliant Labs Halo smart glasses SDK. The Halo glasses run a Lua 5.4 VM on-device and communicate with host apps over BLE.

## SDK
- **Official SDK:** `brilliant_sdk` monorepo (BSD-3-Clause) — Python, Flutter, WebBluetooth
- **Python install:** `pip install brilliant-sdk` (or individually: `brilliant-ble`, `brilliant-msg`)
- **Web install:** `npm install brilliant-sdk`
- **Emulator:** `pip install halo-emulator` then `halo-emulator ./app_dir/`
- **Docs:** https://docs.brilliant.xyz/halo/halo/
- **Repo:** https://github.com/brilliantlabsAR/brilliant_sdk

## Structure
- `projects/python/` — Python host-side projects (each is standalone with its own requirements.txt)
- `projects/web/` — WebBluetooth browser projects
- `projects/lua/` — On-device Lua scripts
- `shared/lua/` — Reusable Lua modules for device-side code
- `scripts/` — Dev environment and tooling scripts
- `docs/` — Research notes and API references

## Conventions
- Each project under `projects/` is self-contained with its own README
- Python projects use `uv` or `pip` with a `requirements.txt`
- Web projects use npm
- Device-side Lua scripts go in a `lua/` subdirectory within each project
