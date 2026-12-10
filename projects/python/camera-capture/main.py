"""Camera Capture — Take photos with Halo and save them locally."""

import asyncio
from pathlib import Path
from brilliant_ble import HaloBle
from brilliant_msg import HaloMsg, TxCamera


async def main():
    ble = HaloBle()
    msg = HaloMsg(ble)

    print("Scanning for Halo...")
    await ble.connect()
    print(f"Connected: {ble.address}")

    print("Capturing photo...")
    camera = TxCamera(auto_exposure=True)
    image_data = await msg.capture(camera)

    output = Path("capture.jpg")
    output.write_bytes(image_data)
    print(f"Saved to {output}")

    await ble.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
