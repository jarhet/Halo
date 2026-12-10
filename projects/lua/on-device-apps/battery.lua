-- Battery level display
while true do
    local level = frame.system.battery_level()
    local text = string.format("Battery: %d%%", level)

    local color = "GREEN"
    if level < 20 then
        color = "RED"
    elseif level < 50 then
        color = "YELLOW"
    end

    frame.display.text(text, 50, 100, { color = color })
    frame.display.show()

    frame.time.sleep(30)
end
