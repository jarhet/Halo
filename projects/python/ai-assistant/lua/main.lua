-- Device-side AI assistant script
-- Handles click detection and display updates from host

frame.display.text("AI Ready", 10, 10, { color = "WHITE" })
frame.display.show()

-- Click events are forwarded to host via brilliant-msg
-- Display updates come from the host Python app
