-- Digital clock displayed on the Halo lens
while true do
    local t = frame.time.date()
    local time_str = string.format("%02d:%02d:%02d", t.hour, t.min, t.sec)

    frame.display.text(time_str, 80, 100, {
        color = "WHITE",
    })
    frame.display.show()

    frame.time.sleep(1)
end
