# AI Assistant

A voice-activated AI assistant that runs through Halo glasses. Captures audio, sends it to an LLM, and displays the response on the Halo lens.

## What it does
- Listens for voice input via Halo microphone
- Transcribes speech (Whisper or similar)
- Sends transcript to an LLM API
- Displays the response on the Halo OLED
- Triggered by click gesture (single/double/long press)

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your API keys
```

## Run

```bash
python main.py
```
