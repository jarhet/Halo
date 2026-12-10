"""IMU Tracker — Read motion and orientation data from Halo."""

import asyncio
import json
from datetime import datetime
from brilliant_ble import HaloBle
from brilliant_msg import HaloMsg, TxImu

OUTPUT_FILE = "imu_log.jsonl"


async def main():
    ble = HaloBle()
    msg = HaloMsg(ble)

    print("Scanning for Halo...")
    await ble.connect()
    print(f"Connected: {ble.address}")

    print("Streaming IMU data (Ctrl+C to stop)...")
    imu = TxImu()

    with open(OUTPUT_FILE, "w") as f:
        try:
            async for reading in msg.stream_imu(imu):
                record = {
                    "timestamp": datetime.now().isoformat(),
                    "direction": reading.direction,
                    "raw": reading.raw,
                }
                f.write(json.dumps(record) + "\n")
                print(f"Direction: {reading.direction}")
        except KeyboardInterrupt:
            pass

    print(f"Log saved to {OUTPUT_FILE}")
    await ble.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
