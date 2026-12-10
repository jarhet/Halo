-- Device-side IMU streaming script
while true do
    local direction = frame.imu.direction()
    local raw = frame.imu.raw()

    local data = string.format(
        "d:%s,ax:%d,ay:%d,az:%d,gx:%d,gy:%d,gz:%d",
        direction,
        raw.accelerometer.x, raw.accelerometer.y, raw.accelerometer.z,
        raw.gyroscope.x, raw.gyroscope.y, raw.gyroscope.z
    )
    frame.bluetooth.send(data)
    frame.time.sleep(0.05) -- ~20Hz
end
