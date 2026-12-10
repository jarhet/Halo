-- Device-side camera capture script
frame.camera.auto()

local function on_tap()
    frame.camera.capture()
    while not frame.camera.image_ready() do
        -- wait for capture
    end
    local data = frame.camera.read()
    frame.bluetooth.send(data)
end

frame.imu.tap_callback(on_tap)
