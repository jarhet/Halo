"""AI Assistant — Voice-activated assistant through Halo glasses."""

import asyncio
import os
import tempfile
import wave
from dotenv import load_dotenv
from brilliant_ble import HaloBle
from brilliant_msg import HaloMsg, TxAudio, TxText, TxClick

load_dotenv()

SAMPLE_RATE = 16000
LISTEN_SECONDS = 5


async def transcribe_audio(audio_bytes: bytes) -> str:
    """Transcribe audio using Whisper."""
    import whisper

    model = whisper.load_model("base")

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        with wave.open(f.name, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(SAMPLE_RATE)
            wf.writeframes(audio_bytes)
        result = model.transcribe(f.name)
        os.unlink(f.name)

    return result["text"].strip()


async def ask_claude(prompt: str) -> str:
    """Send a prompt to Claude and get a response."""
    import anthropic

    client = anthropic.Anthropic()
    message = client.messages.create(
        model="claude-sonnet-5-5",
        max_tokens=200,
        messages=[{"role": "user", "content": prompt}],
    )
    return message.content[0].text


async def main():
    ble = HaloBle()
    msg = HaloMsg(ble)

    print("Scanning for Halo...")
    await ble.connect()
    print(f"Connected: {ble.address}")

    welcome = TxText("AI Assistant Ready", x=10, y=10, color=1)
    await msg.send(welcome)

    print("Waiting for click to start listening...")

    async for click in msg.stream_clicks():
        if click.type == "single":
            listening = TxText("Listening...", x=10, y=10, color=2)
            await msg.send(listening)

            audio = TxAudio(sample_rate=SAMPLE_RATE)
            chunks = []
            async for chunk in msg.stream_audio(audio, duration=LISTEN_SECONDS):
                chunks.append(chunk)
            audio_bytes = b"".join(chunks)

            processing = TxText("Thinking...", x=10, y=10, color=3)
            await msg.send(processing)

            transcript = await transcribe_audio(audio_bytes)
            print(f"You said: {transcript}")

            response = await ask_claude(transcript)
            print(f"Claude: {response}")

            # Truncate for display
            display_text = response[:200]
            result = TxText(display_text, x=10, y=10, color=1)
            await msg.send(result)

        elif click.type == "long":
            print("Long press — exiting.")
            break

    await ble.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
