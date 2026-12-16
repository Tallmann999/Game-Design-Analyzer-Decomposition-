-- Run in Studio Edit via MCP. Returns measured properties and counts as JSON.
assert(not game:GetService("RunService"):IsRunning(), "Use Studio Edit for the scene snapshot")
local workspace = game:GetService("Workspace")
local lighting = game:GetService("Lighting")
local services = {
    "Workspace", "Lighting", "ReplicatedStorage", "ServerStorage", "ReplicatedFirst",
    "ServerScriptService", "StarterGui", "StarterPack", "StarterPlayer", "MaterialService",
    "SoundService", "Teams",
}
local lightingFields = {
    "Ambient", "OutdoorAmbient", "Brightness", "ClockTime", "TimeOfDay", "ExposureCompensation",
    "FogColor", "FogStart", "FogEnd", "GlobalShadows", "ShadowSoftness", "GeographicLatitude",
    "LightingStyle", "PrioritizeLightingQuality", "Technology", "EnvironmentDiffuseScale",
    "EnvironmentSpecularScale", "ColorShift_Top", "ColorShift_Bottom",
}
local postFields = {
    Atmosphere={"Color","Decay","Density","Glare","Haze","Offset"},
    Sky={"CelestialBodiesShown","StarCount","SunAngularSize","MoonAngularSize","SkyboxOrientation"},
    BloomEffect={"Enabled","Intensity","Size","Threshold"},
    BlurEffect={"Enabled","Size"},
    ColorCorrectionEffect={"Enabled","Brightness","Contrast","Saturation","TintColor"},
    ColorGradingEffect={"Enabled","TonemapperPreset"},
    DepthOfFieldEffect={"Enabled","FarIntensity","FocusDistance","InFocusRadius","NearIntensity"},
    SunRaysEffect={"Enabled","Intensity","Spread"},
}
local defaultTexture = {"Texture", "TextureContent"}
local pbr = {"ColorMap","ColorMapContent","NormalMap","NormalMapContent","RoughnessMap",
    "RoughnessMapContent","MetalnessMap","MetalnessMapContent","EmissiveMask","EmissiveMaskContent"}
local imageFields = {
    Decal=defaultTexture, Texture=defaultTexture, ParticleEmitter=defaultTexture,
    Beam=defaultTexture, Trail=defaultTexture,
    ImageLabel={"Image","ImageContent"}, ImageButton={"Image","ImageContent"},
    MeshPart={"TextureID","TextureContent"}, SpecialMesh={"TextureId","TextureContent"},
    SurfaceAppearance=pbr, MaterialVariant=pbr, Shirt={"ShirtTemplate"}, Pants={"PantsTemplate"},
    ShirtGraphic={"Graphic"},
    Sky={"MoonTextureId","SunTextureId","SkyboxBk","SkyboxDn","SkyboxFt","SkyboxLf","SkyboxRt","SkyboxUp"},
}
local effects = {
    ParticleEmitter=true, Beam=true, Trail=true, Smoke=true, Fire=true, Sparkles=true,
    Explosion=true, Highlight=true, PointLight=true, SpotLight=true, SurfaceLight=true,
}
local report = {
    schema_version=2, source_context="studio_edit", input=game.Name,
    captured_at=DateTime.now():ToIsoDate(), place_id=game.PlaceId,
    universe_id=game.GameId, place_version=game.PlaceVersion, studio_version=version(),
    scene_key=table.concat({game.Name, tostring(game.PlaceId), tostring(game.GameId), tostring(game.PlaceVersion)}, "|"),
    services={}, workspace_groups={}, lighting={}, post={}, field_volume_y={},
    unresolved={
        "Динамические объекты и симуляция", "Формулы и серверные настройки",
        "Каталог продаж, цены и телеметрия", "Содержимое облачных ассетов",
    },
}

local function increment(map, key)
    map[key] = (map[key] or 0) + 1
end

local function readProperty(object, name)
    local ok, value = pcall(function() return object[name] end)
    if ok then return value end
    return nil
end

local function properties(object, fields)
    local result = {}
    for _, name in fields do
        local value = readProperty(object, name)
        local kind = typeof(value)
        if kind == "Color3" then
            result[name] = {math.round(255*value.R), math.round(255*value.G), math.round(255*value.B)}
        elseif kind == "Vector3" then
            result[name] = {value.X,value.Y,value.Z}
        elseif kind == "EnumItem" then
            result[name] = value.Name
        elseif kind == "number" or kind == "string" or kind == "boolean" then
            result[name] = value
        end
    end
    return result
end

local function imageKind(value)
    if typeof(value) == "Content" then
        if value.SourceType == Enum.ContentSourceType.None then return "empty" end
        if value.SourceType ~= Enum.ContentSourceType.Uri then return "other" end
        value = value.Uri
    end
    if type(value) ~= "string" or value == "" then return "empty" end
    local uri = value:lower()
    if uri:sub(1,11) == "rbxasset://" then return "local_uri" end
    if uri:sub(1,13) == "rbxassetid://" or uri:sub(1,11) == "rbxthumb://"
        or uri:sub(1,8) == "https://" or uri:sub(1,7) == "http://" then
        return "remote_uri"
    end
    return "other"
end

local function tallyImages(item, stats)
    local fields = imageFields[item.ClassName]
    if not fields then return end
    local slots = {}
    for _, name in fields do
        local raw = readProperty(item, name)
        if raw ~= nil then
            local kind = imageKind(raw)
            increment(stats.image_fields, item.ClassName .. "." .. name .. "." .. kind)
            local slot = (name == "TextureID" or name == "TextureId") and "Texture"
                or name:gsub("Content$", "")
            if kind ~= "empty" then
                slots[slot] = kind
            end
        end
    end
    for slot, kind in slots do
        increment(stats.image_slots, item.ClassName .. "." .. slot .. "." .. kind)
    end
end

local function tallyWorkspace(item, group)
    local branch = report.workspace_groups[group.Name] or {}
    report.workspace_groups[group.Name] = branch
    increment(branch, item.ClassName)
    if not item:IsA("BasePart") or item:IsA("Terrain") then return end
    local frame, size = item.CFrame, item.Size
    local half = (math.abs(frame.RightVector.Y)*size.X + math.abs(frame.UpVector.Y)*size.Y
        + math.abs(frame.LookVector.Y)*size.Z) / 2
    local low, high = frame.Y - half, frame.Y + half
    if group.Name == "FlowerZones" then
        table.insert(report.field_volume_y, {item.Name, math.round(1000*low)/1000, math.round(1000*high)/1000})
    elseif item.Transparency < 0.99 then
        if not report.workspace_y then report.workspace_y = {low, high} end
        report.workspace_y[1] = math.min(report.workspace_y[1], low)
        report.workspace_y[2] = math.max(report.workspace_y[2], high)
    end
end

local visited = 0
local function tally(item, stats)
    visited += 1
    if visited % 1500 == 0 then task.wait() end
    local kind = item.ClassName
    increment(stats.classes, kind)
    tallyImages(item, stats)
    if item:IsA("BasePart") and not item:IsA("Terrain") and item.Transparency < 0.99 then
        increment(stats.materials, item.Material.Name)
        increment(stats.palette, "#" .. item.Color:ToHex():upper())
    end
    if effects[kind] and readProperty(item, "Enabled") == true then
        increment(stats.effects_enabled, kind)
    end
    if kind == "Beam" or kind == "Trail" then
        for _, name in {"Attachment0","Attachment1"} do
            increment(stats.attachment_refs, kind .. (readProperty(item, name) and ".resolved" or ".null"))
        end
    end
end

for _, name in services do
    local service = game:FindFirstChildOfClass(name)
    if not service then continue end
    local stats = {classes={},materials={},palette={},effects_enabled={},attachment_refs={},image_fields={},image_slots={}}
    report.services[name] = stats
    tally(service, stats)
    if service == workspace then
        for _, group in service:GetChildren() do
            tally(group, stats)
            tallyWorkspace(group, group)
            for _, item in group:GetDescendants() do
                tally(item, stats)
                tallyWorkspace(item, group)
            end
        end
    else
        for _, item in service:GetDescendants() do
            tally(item, stats)
        end
    end
end

report.lighting = properties(lighting, lightingFields)
report.settings = {
    Workspace=properties(workspace, {"StreamingEnabled", "StreamingMinRadius", "StreamingTargetRadius",
        "StreamOutBehavior", "StreamingIntegrityMode", "Gravity", "FallenPartsDestroyHeight"}),
    Players=properties(game:GetService("Players"), {"MaxPlayers", "CharacterAutoLoads", "RespawnTime"}),
    StarterPlayer=properties(game:GetService("StarterPlayer"), {"CharacterWalkSpeed", "CharacterJumpPower",
        "CameraMinZoomDistance", "CameraMaxZoomDistance", "DevTouchMovementMode"}),
}
for _, item in lighting:GetChildren() do
    local fields = postFields[item.ClassName]
    if fields then
        table.insert(report.post, {name=item.Name,class=item.ClassName,values=properties(item, fields)})
    end
end
table.sort(report.field_volume_y,function(a,b) return a[1] < b[1] end)
local http = game:GetService("HttpService")
local encoded = http:JSONEncode(report)
if #encoded > 74000 then
    report.workspace_groups = {}
    report.field_volume_y = {}
    table.insert(report.unresolved, "Детализация веток вынесена в страницы collect_studio_details.luau, раздел map")
    encoded = http:JSONEncode(report)
end
if #encoded > 74000 then
    for _, stats in report.services do
        local colors = {}
        for color, count in stats.palette do table.insert(colors, {color, count}) end
        table.sort(colors, function(a,b)
            if a[2] == b[2] then return a[1] < b[1] end
            return a[2] > b[2]
        end)
        stats.palette = {}
        for n=1,math.min(60,#colors) do stats.palette[colors[n][1]]=colors[n][2] end
    end
    table.insert(report.unresolved, "Палитра больших сервисов содержит до 60 преобладающих цветов")
    encoded = http:JSONEncode(report)
end
return encoded
