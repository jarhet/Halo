#!/usr/bin/env bash
set -euo pipefail

echo "=== Halo Development Environment Setup ==="

# Check Python
if ! command -v python3 &>/dev/null; then
    echo "ERROR: python3 not found. Install Python 3.10+."
    exit 1
fi

PYTHON_VERSION=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
echo "Python: $PYTHON_VERSION"

# Create venv if needed
if [ ! -d ".venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv .venv
fi

echo "Activating virtual environment..."
source .venv/bin/activate

# Install SDK
echo "Installing Brilliant Labs SDK..."
pip install --upgrade pip
pip install brilliant-sdk

# Install emulator
echo "Installing Halo emulator..."
pip install halo-emulator

# Install dev tools
echo "Installing dev tools..."
pip install black ruff pytest

echo ""
echo "=== Setup complete ==="
echo "Activate with: source .venv/bin/activate"
echo "Test emulator: halo-emulator projects/python/hello-display"
