-- Shared utilities for Halo Lua apps

local utils = {}

function utils.wrap_text(text, max_width)
    local lines = {}
    local line = ""
    for word in text:gmatch("%S+") do
        if #line + #word + 1 > max_width then
            table.insert(lines, line)
            line = word
        else
            line = #line > 0 and (line .. " " .. word) or word
        end
    end
    if #line > 0 then
        table.insert(lines, line)
    end
    return lines
end

function utils.display_multiline(lines, x, y, spacing, color)
    spacing = spacing or 20
    color = color or "WHITE"
    for i, line in ipairs(lines) do
        frame.display.text(line, x, y + (i - 1) * spacing, { color = color })
    end
    frame.display.show()
end

return utils
