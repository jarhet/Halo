"""Hello Display — Send text and sprites to Halo."""

import asyncio
from brilliant_ble import HaloBle
from brilliant_msg import HaloMsg, TxText


async def main():
    ble = HaloBle()
    msg = HaloMsg(ble)

    print("Scanning for Halo...")
    await ble.connect()
    print(f"Connected: {ble.address}")

    text = TxText("Hello from Halo!", x=50, y=50, color=1)
    await msg.send(text)
    print("Text sent to display.")

    await asyncio.sleep(10)
    await ble.disconnect()
    print("Disconnected.")


if __name__ == "__main__":
    asyncio.run(main())
