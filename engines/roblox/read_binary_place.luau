local fs = require("@lune/fs")
local roblox = require("@lune/roblox")
local stdio = require("@lune/stdio")
local input = require("@lune/process").args[1]

local place = roblox.deserializePlace(fs.readFile(assert(input, "Choose a saved RBXL place")))
for _, item in place:GetDescendants() do
    if item:IsA("LuaSourceContainer") then
        item.Source = ""
    end
end
stdio.write(roblox.serializePlace(place, true))
