-- Set these two literals for each page. Run via execute_luau in Edit.
local auditKind = "map" -- map, objects, points, parameters
local auditPage = 1

assert(not game:GetService("RunService"):IsRunning(), "Use Studio Edit for the scene details")
assert(auditPage >= 1 and auditPage % 1 == 0, "Invalid audit page")
local serviceNames = {"Workspace", "ReplicatedStorage", "ServerStorage", "ServerScriptService", "StarterGui",
    "StarterPlayer", "StarterPack", "Lighting", "SoundService", "MaterialService"}
local rows = {}
local processed = 0

local function yieldPeriodically()
    processed += 1
    if processed % 1500 == 0 then task.wait() end
end

local function vector(v)
    return {math.round(v.X * 1000) / 1000, math.round(v.Y * 1000) / 1000, math.round(v.Z * 1000) / 1000}
end

local function readAttribute(v)
    local kind = typeof(v)
    if kind == "number" and v == v and math.abs(v) < math.huge then return v end
    if kind == "boolean" then return v end
    if kind == "Vector3" then return vector(v) end
    if kind == "Vector2" then return {v.X, v.Y} end
    if kind == "Color3" then return "#" .. v:ToHex() end
    if kind == "EnumItem" then return v.Name end
    return nil
end

local function allowedKey(k)
    k = k:lower()
    for _, word in {"password","secret","apikey","authorization","token","webhook","cookie","userid","owner",
        "username","email","private","credential"} do
        if k:find(word, 1, true) then return false end
    end
    return true
end

local positions = {}
local function siblingPosition(parent, item)
    if not positions[parent] then
        local names, indices = {}, {}
        for _, peer in parent:GetChildren() do
            names[peer.Name] = (names[peer.Name] or 0) + 1
            indices[peer] = names[peer.Name]
        end
        positions[parent] = {names=names, indices=indices}
    end
    local siblings = positions[parent]
    return siblings.indices[item], siblings.names[item.Name]
end

local function hierarchy(i)
    local name = i:GetFullName()
    local ordinals = {}
    local current = i
    while current.Parent and current.Parent ~= game do
        local ordinal, matches = siblingPosition(current.Parent, current)
        if matches and matches > 1 then
            local level = 0
            local p = current
            while p and p ~= game do level += 1; p = p.Parent end
            table.insert(ordinals, tostring(level) .. "." .. tostring(ordinal))
        end
        current = current.Parent
    end
    return if #ordinals > 0 then name .. " [" .. table.concat(ordinals, "/") .. "]" else name
end

local function inspectBranch(branch)
    local detail = {name=branch.Name, id=hierarchy(branch), class=branch.ClassName, total=0, parts=0,
        anchored=0, collide=0, invisible=0}
    local minv = Vector3.new(math.huge, math.huge, math.huge)
    local maxv = Vector3.new(-math.huge, -math.huge, -math.huge)
    local function step(i)
        yieldPeriodically()
        detail.total += 1
        if not i:IsA("BasePart") or i:IsA("Terrain") then return end
        detail.parts += 1
        if i.Anchored then detail.anchored += 1 end
        if i.CanCollide then detail.collide += 1 end
        if i.Transparency >= 0.99 then detail.invisible += 1 end
        local c, s = i.CFrame, i.Size
        local reach = (c.RightVector:Abs()*s.X + c.UpVector:Abs()*s.Y + c.LookVector:Abs()*s.Z)/2
        minv = minv:Min(c.Position - reach)
        maxv = maxv:Max(c.Position + reach)
    end
    step(branch)
    for _, i in branch:GetDescendants() do step(i) end
    if detail.parts > 0 then detail.bounds = {vector(minv), vector(maxv)} end
    return detail
end

local bucketSuffixes = {
    plot={"pen","pens","plots","tycoons","ranches","playerplots"},
    zone={"stages","biomes","levels","zones","rooms","islands","regions","maps","checkpoints"},
    machine={"machines","trainers","stations","upgrades","training"},
    shop={"shops","stores","vendors"},
    creature={"dinos","creatures","animals","pets","enemies","monsters","npcs"},
    vehicle={"vehicles","mounts","boats","cars"},
}
local explicitCategories = {
    plot="plot", zone="zone", machine="machine", shop="shop", creature="creature", vehicle="vehicle",
    resource="resource", objective="objective", reward="reward", other="other",
}

local function category(i)
    local explicit = i:GetAttribute("AuditCategory")
    if type(explicit) == "string" and explicitCategories[explicit:lower()] then
        return explicitCategories[explicit:lower()]
    end
    local container = i.Parent
    if not container or container == game then return nil end
    local key = container.Name:lower():gsub("[^%w]", "")
    for kind, suffixes in bucketSuffixes do
        for _, suffix in suffixes do
            if key == suffix or (#suffix >= 4 and key:sub(-#suffix) == suffix) then
                return kind
            end
        end
    end
    if i:IsA("Model") and (i:GetAttribute("Capacity") ~= nil and i:GetAttribute("Plot") ~= nil) then
        return "plot"
    end
    return nil
end

local measureKeys = {"Level","Capacity","Count","Banked","Full","Price","Income","IncomePerSecond",
    "Grip","GripRequired","GripPerRep","Health","Damage","Weight","Speed","Multiplier","Unlocked",
    "Rarity","Cooldown","MaxPlayers"}
local function objectEntry(i, section, cat)
    local out = {id=hierarchy(i), name=i.Name, class=i.ClassName, service=section, category=cat,
        properties={}}
    for _, k in measureKeys do
        local attribute = i:GetAttribute(k)
        local measured = readAttribute(attribute)
        if measured ~= nil then out.properties[k]=measured end
        if k == "Rarity" and type(attribute)=="string" and attribute:match("^[%w _%-]+$") and #attribute<35 then
            out.properties.Rarity=attribute
        end
    end
    if i:IsA("Model") and i:FindFirstChildWhichIsA("BasePart",true) then
        local frame, size = i:GetBoundingBox()
        out.position = vector(frame.Position)
        out.size = vector(size)
    elseif i:IsA("BasePart") and not i:IsA("Terrain") then
        out.position=vector(i.Position)
        out.size=vector(i.Size)
    end
    return out
end

local function parameterEntries(i, section)
    local valueNode = i:IsA("ValueBase")
    if valueNode then
        local parent = i.Parent
        valueNode = parent and (parent:IsA("Configuration") or parent:GetAttribute("AuditParameters") == true)
    end
    if not (i:IsA("Configuration") or valueNode or i:GetAttribute("AuditParameters") == true) then return end
    local path
    for k,v in i:GetAttributes() do
        if allowedKey(k) then
            local measured=readAttribute(v)
            if measured~=nil then
                if not path then path=hierarchy(i) end
                table.insert(rows,{id=path, name=i.Name, class=i.ClassName, service=section, key=k, value=measured})
            end
        end
    end
    if i:IsA("NumberValue") or i:IsA("IntValue") or i:IsA("BoolValue") or i:IsA("Vector3Value") or i:IsA("Color3Value") then
        if allowedKey(i.Name) then
            local v=readAttribute(i.Value)
            if v~=nil then table.insert(rows,{id=path or hierarchy(i), name=i.Name,class=i.ClassName,
                service=section,key="Value",value=v}) end
        end
    end
end

if auditKind == "map" then
    for _, i in workspace:GetChildren() do table.insert(rows,inspectBranch(i)) end
elseif auditKind == "objects" or auditKind == "points" or auditKind == "parameters" then
    for _, section in serviceNames do
        if auditKind == "points" and section ~= "Workspace" then continue end
        local root = game:FindFirstChildOfClass(section)
        if not root then continue end
        for _, i in root:GetDescendants() do
            yieldPeriodically()
            if auditKind == "objects" then
                if i:IsA("Model") or i:IsA("Folder") or i:IsA("BasePart") or i:IsA("Configuration") then
                    local cat=category(i)
                    if cat then table.insert(rows,objectEntry(i,section,cat)) end
                end
            elseif auditKind == "points" then
                if i:IsA("SpawnLocation") then
                    table.insert(rows,{name=i.Name, id=hierarchy(i), class=i.ClassName, enabled=i.Enabled,
                        position=vector(i.Position)})
                elseif i:IsA("ProximityPrompt") then
                    local anc=i.Parent
                    local p
                    if anc:IsA("Attachment") then p=anc.WorldPosition
                    elseif anc:IsA("BasePart") then p=anc.Position
                    elseif anc:IsA("Model") then p=anc:GetPivot().Position end
                    table.insert(rows,{name=i.Name,id=hierarchy(i),class=i.ClassName,enabled=i.Enabled,
                        action=i.ActionText:sub(1,160),distance=i.MaxActivationDistance,hold=i.HoldDuration,
                        position=if p then vector(p) else nil})
                end
            else
                parameterEntries(i,section)
            end
        end
    end
else
    error("Unknown audit section " .. auditKind)
end

table.sort(rows,function(a,b)
    if a.id==b.id then return (a.key or "") < (b.key or "") end
    return a.id < b.id
end)
local totalValues = #rows
if auditKind == "parameters" then
    local grouped, last = {}, nil
    for _, row in rows do
        if not last or last.id ~= row.id or #last.values >= 120 then
            last={id=row.id, name=row.name, class=row.class, service=row.service, values={}}
            table.insert(grouped,last)
        end
        table.insert(last.values,{row.key,row.value})
    end
    rows=grouped
end
local http = game:GetService("HttpService")
local allPages = {{}}
local used=0
for _,row in rows do
    local bytes=#http:JSONEncode(row)+1
    assert(bytes < 65000, "An audit row is too large to export through Studio MCP")
    if used+bytes>=65000 then table.insert(allPages,{}) used=0 end
    table.insert(allPages[#allPages],row)
    used+=bytes
end
assert(auditPage <= #allPages, "Audit page is beyond the available rows")
return http:JSONEncode({
    schema_version=2, source_context="studio_detail", kind=auditKind, page=auditPage,
    pages=#allPages,total=#rows,total_values=totalValues,rows=allPages[auditPage],
    captured_at=DateTime.now():ToIsoDate(),
    scene_key=table.concat({game.Name, tostring(game.PlaceId), tostring(game.GameId), tostring(game.PlaceVersion)}, "|"),
})
