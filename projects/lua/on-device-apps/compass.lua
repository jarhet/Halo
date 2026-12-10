-- IMU-based compass heading display
while true do
    local direction = frame.imu.direction()
    local heading = string.format("Heading: %s", direction)

    frame.display.text(heading, 50, 100, { color = "CYAN" })
    frame.display.show()

    frame.time.sleep(0.1)
end
