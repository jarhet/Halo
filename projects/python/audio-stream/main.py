"""Audio Stream — Stream microphone audio from Halo to host."""

import asyncio
import wave
from brilliant_ble import HaloBle
from brilliant_msg import HaloMsg, TxAudio

SAMPLE_RATE = 16000
DURATION_SECONDS = 10
OUTPUT_FILE = "recording.wav"


async def main():
    ble = HaloBle()
    msg = HaloMsg(ble)

    print("Scanning for Halo...")
    await ble.connect()
    print(f"Connected: {ble.address}")

    print(f"Recording {DURATION_SECONDS}s of audio...")
    audio = TxAudio(sample_rate=SAMPLE_RATE)
    chunks = []

    async for chunk in msg.stream_audio(audio, duration=DURATION_SECONDS):
        chunks.append(chunk)

    all_audio = b"".join(chunks)

    with wave.open(OUTPUT_FILE, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(all_audio)

    print(f"Saved {len(all_audio)} bytes to {OUTPUT_FILE}")
    await ble.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
