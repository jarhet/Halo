-- Device-side audio streaming script
frame.microphone.start({ sample_rate = 16000 })

while true do
    local samples = frame.microphone.read(512)
    if samples then
        frame.bluetooth.send(samples)
    end
end
