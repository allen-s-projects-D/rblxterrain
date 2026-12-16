-- SPDX-License-Identifier: MIT
-- RBLX Terrain Studio companion plugin for Roblox Studio.
-- Import the four files from one tile folder:
--   Height.raw16, Colormap.raw24, Height.json, palette.json
-- These raw streams preserve the exact sample bytes used by the PNG exporters.

local ChangeHistoryService = game:GetService("ChangeHistoryService")
local HttpService = game:GetService("HttpService")
local StudioService = game:GetService("StudioService")
local Terrain = workspace.Terrain

local toolbar = plugin:CreateToolbar("RBLX Terrain")
local toggleButton = toolbar:CreateButton(
    "RBLXTerrainStudio",
    "Open RBLX Terrain Studio voxel importer",
    ""
)
toggleButton.ClickableWhenViewportHidden = true

local widgetInfo = DockWidgetPluginGuiInfo.new(
    Enum.InitialDockState.Float,
    false,
    true,
    440,
    400,
    340,
    300
)
local widget = plugin:CreateDockWidgetPluginGui("RBLXTerrainStudioWidget", widgetInfo)
widget.Title = "RBLX Terrain Studio"

local root = Instance.new("Frame")
root.Name = "Root"
root.BackgroundColor3 = Color3.fromRGB(30, 32, 36)
root.BorderSizePixel = 0
root.Size = UDim2.fromScale(1, 1)
root.Parent = widget

local padding = Instance.new("UIPadding")
padding.PaddingTop = UDim.new(0, 12)
padding.PaddingBottom = UDim.new(0, 12)
padding.PaddingLeft = UDim.new(0, 12)
padding.PaddingRight = UDim.new(0, 12)
padding.Parent = root

local layout = Instance.new("UIListLayout")
layout.Padding = UDim.new(0, 8)
layout.SortOrder = Enum.SortOrder.LayoutOrder
layout.Parent = root

local function makeLabel(text, height, order)
    local label = Instance.new("TextLabel")
    label.BackgroundTransparency = 1
    label.TextColor3 = Color3.fromRGB(230, 232, 236)
    label.Font = Enum.Font.BuilderSans
    label.TextSize = 14
    label.TextWrapped = true
    label.TextXAlignment = Enum.TextXAlignment.Left
    label.Size = UDim2.new(1, 0, 0, height)
    label.LayoutOrder = order
    label.Text = text
    label.Parent = root
    return label
end

local function makeButton(text, order)
    local button = Instance.new("TextButton")
    button.BackgroundColor3 = Color3.fromRGB(58, 91, 132)
    button.BorderSizePixel = 0
    button.TextColor3 = Color3.fromRGB(255, 255, 255)
    button.Font = Enum.Font.BuilderSansBold
    button.TextSize = 14
    button.Size = UDim2.new(1, 0, 0, 34)
    button.LayoutOrder = order
    button.Text = text
    button.Parent = root
    return button
end

local function makeInput(labelText, defaultText, order)
    local holder = Instance.new("Frame")
    holder.BackgroundTransparency = 1
    holder.Size = UDim2.new(1, 0, 0, 50)
    holder.LayoutOrder = order
    holder.Parent = root

    local label = Instance.new("TextLabel")
    label.BackgroundTransparency = 1
    label.TextColor3 = Color3.fromRGB(220, 222, 226)
    label.Font = Enum.Font.BuilderSans
    label.TextSize = 13
    label.TextXAlignment = Enum.TextXAlignment.Left
    label.Size = UDim2.new(1, 0, 0, 18)
    label.Text = labelText
    label.Parent = holder

    local input = Instance.new("TextBox")
    input.BackgroundColor3 = Color3.fromRGB(45, 48, 54)
    input.BorderSizePixel = 0
    input.TextColor3 = Color3.fromRGB(255, 255, 255)
    input.Font = Enum.Font.Code
    input.TextSize = 14
    input.ClearTextOnFocus = false
    input.Size = UDim2.new(1, 0, 0, 28)
    input.Position = UDim2.fromOffset(0, 20)
    input.Text = defaultText
    input.Parent = holder
    return input
end

local helpLabel = makeLabel(
    "Load all four files from one tile. For custom palettes, prepare the slots before importing Height.png and Colormap.png through Terrain Editor. The native importer is recommended for large maps.",
    70,
    1
)
local importButton = makeButton("1. Select tile package files", 2)
local caveInput = makeInput("Cave tunnel strength (0 disables, 0.0–0.20)", "0.00", 3)
local foundationInput = makeInput("Solid foundation below sea level (studs)", "64", 4)
local buildButton = makeButton("2. Write voxel Terrain", 5)
local cancelButton = makeButton("Cancel current import", 6)
cancelButton.BackgroundColor3 = Color3.fromRGB(115, 66, 58)
local statusLabel = makeLabel("No tile loaded.", 56, 7)

local imported = nil
local cancelRequested = false
local importing = false
local importWriteCount = 0
local importCancelled = false

local function setStatus(message)
    statusLabel.Text = message
end

local function fileContentsByName(files)
    local result = {}
    for _, file in ipairs(files) do
        if file:IsA("File") then
            result[file.Name] = file:GetBinaryContents()
        end
    end
    return result
end

local function decodeJson(contents, label)
    if type(contents) ~= "string" then
        error("Missing " .. label)
    end
    local ok, value = pcall(function()
        return HttpService:JSONDecode(contents)
    end)
    if not ok then
        error("Could not decode " .. label .. ": " .. tostring(value))
    end
    return value
end

local function buildPalette(paletteData)
    if type(paletteData.materials) ~= "table" then
        error("palette.json has no materials list")
    end
    local byColor = {}
    local byName = {}
    local usedSlots = {}
    local solidCount = 0
    for _, material in ipairs(paletteData.materials) do
        if type(material) ~= "table" or type(material.name) ~= "string" or material.name == "" then
            error("Palette material entry has no valid name")
        end
        if byName[material.name] then
            error("Duplicate material name in palette: " .. material.name)
        end
        if type(material.rgb) ~= "table" or #material.rgb ~= 3 then
            error("Palette material needs exactly three RGB channels: " .. material.name)
        end
        for _, channel in ipairs(material.rgb) do
            if type(channel) ~= "number" or channel < 0 or channel > 255 or channel % 1 ~= 0 then
                error("Palette RGB channels must be integer bytes: " .. material.name)
            end
        end
        local key = string.format("%d,%d,%d", material.rgb[1], material.rgb[2], material.rgb[3])
        if byColor[key] then
            error("Duplicate RGB material key in palette: " .. key)
        end
        byColor[key] = material
        byName[material.name] = material
        if material.name ~= "Air" and material.name ~= "Water" then
            solidCount += 1
        end
        if material.custom then
            local slot = tonumber(material.slot_index)
            if not slot or slot % 1 ~= 0 or slot < 23 or slot > 63 or usedSlots[slot] then
                error("Additional custom material slots must be unique integers from 23 through 63")
            end
            usedSlots[slot] = true
        end
    end
    if solidCount == 0 then
        error("Palette requires at least one solid terrain material")
    end
    return byColor, byName
end

local function prepareFiles(files)
    local byName = fileContentsByName(files)
    local heightBytes = byName["Height.raw16"]
    local colorBytes = byName["Colormap.raw24"]
    local metadataBytes = byName["Height.json"]
    local paletteBytes = byName["palette.json"]
    if not heightBytes or not colorBytes or not metadataBytes or not paletteBytes then
        error("Select Height.raw16, Colormap.raw24, Height.json, and palette.json from one tile folder")
    end

    local metadata = decodeJson(metadataBytes, "Height.json")
    local palette = decodeJson(paletteBytes, "palette.json")
    local width = tonumber(metadata.width_samples)
    local depth = tonumber(metadata.height_samples)
    if not width or not depth or width < 2 or depth < 2 or
        width % 1 ~= 0 or depth % 1 ~= 0 or width > 4096 or depth > 4096 then
        error("Heightmap metadata has invalid sample dimensions (expected 2-4096 integer samples per axis)")
    end
    if tonumber(metadata.studs_per_pixel) ~= 4 or
        tonumber(metadata.width_studs) ~= width * 4 or
        tonumber(metadata.depth_studs) ~= depth * 4 then
        error("Heightmap metadata must describe one 4-stud Terrain voxel per pixel")
    end
    local minHeight = tonumber(metadata.heightmap_minimum_y_studs)
    local maxHeight = tonumber(metadata.heightmap_maximum_y_studs)
    if not minHeight or not maxHeight or maxHeight <= minHeight then
        error("Heightmap metadata has an invalid shared black-to-white elevation range")
    end
    if #heightBytes ~= width * depth * 2 then
        error("Height.raw16 byte count does not match metadata dimensions")
    end
    if #colorBytes ~= width * depth * 3 then
        error("Colormap.raw24 byte count does not match metadata dimensions")
    end
    local byColor, byName = buildPalette(palette)
    return {
        heightBytes = heightBytes,
        colorBytes = colorBytes,
        metadata = metadata,
        palette = palette,
        byColor = byColor,
        byName = byName,
        width = width,
        depth = depth
    }
end

local function readHeight(data, pixelX, pixelZ)
    -- Export streams use PNG top-to-bottom order. Voxel Z indices increase
    -- from south to north, so reverse the row index when reading raw files.
    local imageRow = data.depth - pixelZ
    local index = (imageRow * data.width + pixelX - 1) * 2 + 1
    local high = string.byte(data.heightBytes, index)
    local low = string.byte(data.heightBytes, index + 1)
    return high * 256 + low
end

local function readSurfaceMaterial(data, pixelX, pixelZ)
    local imageRow = data.depth - pixelZ
    local index = (imageRow * data.width + pixelX - 1) * 3 + 1
    local red = string.byte(data.colorBytes, index)
    local green = string.byte(data.colorBytes, index + 1)
    local blue = string.byte(data.colorBytes, index + 2)
    local key = string.format("%d,%d,%d", red, green, blue)
    local material = data.byColor[key]
    if not material then
        error(string.format("Unknown colormap RGB key %s at pixel %d,%d", key, pixelX, pixelZ))
    end
    return material
end

local function enumMaterial(material, fallback)
    local name = material and (material.enum or material.base_material)
    if type(name) == "string" then
        local value = Enum.Material[name]
        if value then
            return value
        end
    end
    return fallback
end

local function colorMatches(color, rgb)
    return color ~= nil and
        math.abs(color.R - rgb[1] / 255) < (1 / 510) and
        math.abs(color.G - rgb[2] / 255) < (1 / 510) and
        math.abs(color.B - rgb[3] / 255) < (1 / 510)
end

local function prepareMaterialSlots(data, usedNames)
    local customUsed = false
    for name in pairs(usedNames) do
        local entry = data.byName[name]
        if entry and entry.custom then
            customUsed = true
            break
        end
    end
    if not customUsed then
        return false, {}
    end

    local slots = { Air = 0, Water = 1 }
    local names = {}
    for name in pairs(usedNames) do
        if name ~= "Air" and name ~= "Water" then
            table.insert(names, name)
        end
    end
    table.sort(names)

    -- Additional custom materials use fixed, palette-declared slots. Never
    -- allocate them from pairs() order or rewrite a slot already used by a place.
    for _, name in ipairs(names) do
        local entry = data.byName[name]
        if entry and entry.custom then
            local slot = tonumber(entry.slot_index)
            if not slot or slot % 1 ~= 0 or slot < 23 or slot > 63 then
                error("Invalid Expanded Terrain custom slot for " .. name .. " (expected 23-63)")
            end
            local base = enumMaterial({ enum = entry.base_material or entry.enum }, nil)
            if not base then
                error("Invalid base terrain material for custom slot " .. name)
            end
            local variant = tostring(entry.material_variant or "")
            local expectedColor = Color3.fromRGB(entry.rgb[1], entry.rgb[2], entry.rgb[3])
            local ok, existingBase, existingVariant, existingColor = pcall(function()
                return Terrain:GetMaterialSlot(slot)
            end)
            if not ok then
                error("Could not inspect Expanded Terrain slot " .. tostring(slot) .. ": " .. tostring(existingBase))
            end
            if existingBase == nil then
                local setOk, setError = pcall(function()
                    Terrain:SetMaterialSlot(slot, base, variant, expectedColor)
                end)
                if not setOk then
                    error("Could not configure Expanded Terrain slot " .. tostring(slot) ..
                        " for " .. name .. ": " .. tostring(setError) ..
                        ". Enable Expanded Terrain for this place, then reopen it.")
                end
            elseif existingBase ~= base or existingVariant ~= variant or not colorMatches(existingColor, entry.rgb) then
                error("Expanded Terrain slot " .. tostring(slot) .. " is already configured differently from palette material " ..
                    name .. ". Resolve the slot conflict in Studio before importing.")
            end
            slots[name] = slot
        end
    end

    -- Stock materials keep their native terrain presets. Resolve their existing
    -- slots by base Enum.Material and empty variant; never overwrite slots 2-22.
    for _, name in ipairs(names) do
        if not slots[name] then
            local entry = data.byName[name]
            if not entry and name == "Rock" then
                entry = { name = "Rock", enum = "Rock", base_material = "Rock" }
            end
            if not entry then
                error("Terrain material " .. name .. " is missing from palette.json")
            end
            local base = enumMaterial({ enum = entry.base_material or entry.enum }, nil)
            if not base then
                error("Palette material " .. name .. " does not reference a valid Roblox terrain material")
            end
            local foundSlot = nil
            for slot = 2, 22 do
                local ok, slotBase, slotVariant, slotColor = pcall(function()
                    return Terrain:GetMaterialSlot(slot)
                end)
                if ok and slotBase == base and
                    (slotVariant == nil or slotVariant == "") and
                    colorMatches(slotColor, entry.rgb) then
                    foundSlot = slot
                    break
                end
            end
            if not foundSlot then
                error("Could not find the existing Expanded Terrain stock slot for " .. name ..
                    ". Verify the place's default terrain material slots before importing custom materials.")
            end
            slots[name] = foundSlot
        end
    end
    return true, slots
end

local function validateVoxelReadback(data, columns, minX, minZ, yMin, yCells,
                                   fallbackEntry, rockEntry, seaLevel, useMaterialSlots, materialSlots)
    local width, depth = data.width, data.depth
    local candidates = {
        { 1, 1 },
        { width, 1 },
        { 1, depth },
        { width, depth },
        { math.floor((width + 1) / 2), math.floor((depth + 1) / 2) },
    }
    local samples = {}
    local seen = {}
    for _, candidate in ipairs(candidates) do
        local key = tostring(candidate[1]) .. ":" .. tostring(candidate[2])
        if not seen[key] then
            seen[key] = true
            table.insert(samples, candidate)
        end
    end
    local verified = 0
    local materialChannel = useMaterialSlots and "SolidMaterialIndex" or "SolidMaterial"
    for _, sample in ipairs(samples) do
        local pixelX, pixelZ = sample[1], sample[2]
        local surface = columns[pixelX][pixelZ]
        local voxelY = math.clamp(
            math.ceil((surface.height - yMin) / 4 - 1e-9) - 1,
            0,
            yCells - 1
        )
        local cellBottom = yMin + voxelY * 4
        local expectedOccupancy = math.clamp((surface.height - cellBottom) / 4, 0, 1)
        local x0 = minX + (pixelX - 1) * 4
        local z0 = minZ + (pixelZ - 1) * 4
        local region = Region3.new(
            Vector3.new(x0, cellBottom, z0),
            Vector3.new(x0 + 4, cellBottom + 4, z0 + 4)
        )
        local result = Terrain:ReadVoxelChannels(region, 4, { "SolidOccupancy", materialChannel })
        local actualOccupancy = result.SolidOccupancy[1][1][1]
        if math.abs(actualOccupancy - expectedOccupancy) > 0.04 then
            error(string.format(
                "Studio read-back mismatch at pixel %d,%d: expected occupancy %.3f, got %.3f",
                pixelX, pixelZ, expectedOccupancy, actualOccupancy
            ))
        end

        if expectedOccupancy > 0.05 then
            local chosen = surface.material
            if chosen.name == "Water" then
                chosen = data.byName.Mud or data.byName.Sand or fallbackEntry
            elseif chosen.name == "Air" then
                chosen = fallbackEntry
            end
            if surface.height - cellBottom > 8 then
                chosen = rockEntry
            end
            if useMaterialSlots then
                local expectedSlot = materialSlots[chosen.name]
                local actualSlot = result.SolidMaterialIndex[1][1][1]
                if expectedSlot == nil or actualSlot ~= expectedSlot then
                    error(string.format(
                        "Studio read-back material slot mismatch at pixel %d,%d: expected %s (slot %s), got %s",
                        pixelX, pixelZ, chosen.name, tostring(expectedSlot), tostring(actualSlot)
                    ))
                end
            else
                local expectedMaterial = enumMaterial(chosen, fallbackEntry and enumMaterial(fallbackEntry, Enum.Material.Ground) or Enum.Material.Ground)
                local actualMaterial = result.SolidMaterial[1][1][1]
                if actualMaterial ~= expectedMaterial then
                    error(string.format(
                        "Studio read-back material mismatch at pixel %d,%d: expected %s, got %s",
                        pixelX, pixelZ, tostring(expectedMaterial), tostring(actualMaterial)
                    ))
                end
            end
        end
        if surface.material.name == "Water" and seaLevel > surface.height then
            local liquidY = math.floor((seaLevel - 1e-6 - yMin) / 4)
            if liquidY >= 0 and liquidY < yCells then
                local liquidBottom = yMin + liquidY * 4
                local liquidTop = liquidBottom + 4
                local expectedLiquid = math.clamp(
                    (math.min(liquidTop, seaLevel) - math.max(liquidBottom, surface.height)) / 4,
                    0,
                    1
                )
                local liquidRegion = Region3.new(
                    Vector3.new(x0, liquidBottom, z0),
                    Vector3.new(x0 + 4, liquidTop, z0 + 4)
                )
                local liquidData = Terrain:ReadVoxelChannels(liquidRegion, 4, { "LiquidOccupancy" })
                local actualLiquid = liquidData.LiquidOccupancy[1][1][1]
                if math.abs(actualLiquid - expectedLiquid) > 0.04 then
                    error(string.format(
                        "Studio read-back liquid mismatch at pixel %d,%d: expected %.3f, got %.3f",
                        pixelX, pixelZ, expectedLiquid, actualLiquid
                    ))
                end
            end
        end
        verified += 1
    end
    return verified, #samples
end

local function buildVoxelTile(data, caveStrength, foundationDepth)
    local meta = data.metadata
    local studsPerPixel = tonumber(meta.studs_per_pixel) or 4
    if studsPerPixel ~= 4 then
        error("This importer requires the 4-stud Roblox Terrain voxel grid")
    end
    local widthStuds = tonumber(meta.width_studs)
    local depthStuds = tonumber(meta.depth_studs)
    local originX = tonumber(meta.tile_origin_x_studs)
    local originZ = tonumber(meta.tile_origin_z_studs)
    local seaLevel = tonumber(meta.sea_level_y_studs)
    local minHeight = tonumber(meta.heightmap_minimum_y_studs)
    local maxHeight = tonumber(meta.heightmap_maximum_y_studs)
    if not widthStuds or not depthStuds or not originX or not originZ or
        not seaLevel or not minHeight or not maxHeight then
        error("Height.json is missing world position or height range metadata")
    end
    if math.abs(widthStuds / data.width - 4) > 0.001 or
        math.abs(depthStuds / data.depth - 4) > 0.001 then
        error("Tile dimensions are not exactly 4 studs per pixel")
    end

    local minX = originX - widthStuds * 0.5
    local minZ = originZ - depthStuds * 0.5
    if math.abs(minX / 4 - math.round(minX / 4)) > 0.001 or
        math.abs(minZ / 4 - math.round(minZ / 4)) > 0.001 then
        error("Tile origin must align to the 4-stud voxel grid. Adjust the Blender tile origin to a multiple of 4.")
    end
    local yMin = math.floor((minHeight - foundationDepth) / 4) * 4
    local yMax = math.ceil(maxHeight / 4) * 4
    local yCells = math.floor((yMax - yMin) / 4 + 0.5)
    if yCells < 1 then
        error("Invalid vertical voxel range")
    end

    local totalVoxels = data.width * data.depth * yCells
    if totalVoxels > 30000000 then
        error(string.format(
            "Direct voxel import would write %s cells. This mode is intended for smaller feature tiles (limit 30 million cells); use Studio's native Heightmap Importer for large world tiles.",
            string.format("%.0f", totalVoxels)
        ))
    end

    -- Decode each source pixel once. Re-reading raw binary strings for every
    -- vertical voxel would multiply file I/O by the terrain height.
    local columns = table.create(data.width)
    local usedNames = {}
    for pixelX = 1, data.width do
        local column = table.create(data.depth)
        for pixelZ = 1, data.depth do
            local q = readHeight(data, pixelX, pixelZ)
            local surfaceY = minHeight + (q / 65535) * (maxHeight - minHeight)
            local surfaceEntry = readSurfaceMaterial(data, pixelX, pixelZ)
            column[pixelZ] = { height = surfaceY, material = surfaceEntry }
            usedNames[surfaceEntry.name] = true
        end
        columns[pixelX] = column
    end
    local fallbackEntry = data.byName.Ground or data.byName.Grass
    if not fallbackEntry then
        for _, material in ipairs(data.palette.materials) do
            if material.name ~= "Air" and material.name ~= "Water" then
                fallbackEntry = material
                break
            end
        end
    end
    if not fallbackEntry then
        error("palette.json has no usable solid fallback material")
    end
    local rockEntry = data.byName.Rock or fallbackEntry
    local waterBedEntry = data.byName.Mud or data.byName.Sand or fallbackEntry
    usedNames[rockEntry.name] = true
    usedNames[fallbackEntry.name] = true
    if usedNames.Water then
        usedNames[waterBedEntry.name] = true
    end
    local useMaterialSlots, materialSlots = prepareMaterialSlots(data, usedNames)
    local fallbackMaterial = enumMaterial(fallbackEntry, Enum.Material.Ground)
    local rockMaterial = enumMaterial(rockEntry, fallbackMaterial)
    local airMaterial = Enum.Material.Air
    local materialEnums = { [rockEntry.name] = rockMaterial }
    for name in pairs(usedNames) do
        materialEnums[name] = enumMaterial(data.byName[name], fallbackMaterial)
    end

    local maxChunkXY = 128
    local maxVoxelsPerWrite = 4000000
    local chunkY = math.max(1, math.floor(maxVoxelsPerWrite / (maxChunkXY * maxChunkXY)))
    local chunkCountX = math.ceil(data.width / maxChunkXY)
    local chunkCountZ = math.ceil(data.depth / maxChunkXY)
    local chunkCountY = math.ceil(yCells / chunkY)
    local totalWrites = chunkCountX * chunkCountZ * chunkCountY
    local completedWrites = 0
    local startClock = os.clock()

    for xStart = 1, data.width, maxChunkXY do
        local sizeX = math.min(maxChunkXY, data.width - xStart + 1)
        for zStart = 1, data.depth, maxChunkXY do
            local sizeZ = math.min(maxChunkXY, data.depth - zStart + 1)
            for yStart = 0, yCells - 1, chunkY do
                if cancelRequested then
                    importCancelled = true
                    if completedWrites > 0 then
                        setStatus("Import cancelled after " .. tostring(completedWrites) .. " write(s). Use one Undo to revert the partial tile.")
                    else
                        setStatus("Import cancelled before the first write; no terrain changes were made.")
                    end
                    return
                end
                local sizeY = math.min(chunkY, yCells - yStart)
                local solidMaterials = table.create(sizeX)
                local solidOccupancies = table.create(sizeX)
                local liquidOccupancies = table.create(sizeX)

                for localX = 1, sizeX do
                    local pixelX = xStart + localX - 1
                    local matX = table.create(sizeY)
                    local occX = table.create(sizeY)
                    local liquidX = table.create(sizeY)
                    for localY = 1, sizeY do
                        local voxelY = yStart + localY - 1
                        local cellBottom = yMin + voxelY * 4
                        local matY = table.create(sizeZ)
                        local occY = table.create(sizeZ)
                        local liquidY = table.create(sizeZ)
                        for localZ = 1, sizeZ do
                            local pixelZ = zStart + localZ - 1
                            local column = columns[pixelX][pixelZ]
                            local surfaceY = column.height
                            local cellTop = cellBottom + 4
                            local solidOccupancy = math.clamp((surfaceY - cellBottom) / 4, 0, 1)
                            local surfaceEntry = column.material
                            local chosenEntry = surfaceEntry
                            if surfaceEntry.name == "Water" then
                                -- Water is written to LiquidOccupancy, never as a
                                -- solid material. Use the seabed material configured
                                -- above so custom slot setup and voxel writes agree.
                                chosenEntry = waterBedEntry
                            end
                            local materialName = "Air"
                            local materialValue = airMaterial
                            if solidOccupancy > 0 and (surfaceY - cellBottom) > 8 then
                                materialName = rockEntry.name
                                materialValue = rockMaterial
                            elseif chosenEntry and chosenEntry.name ~= "Water" and chosenEntry.name ~= "Air" then
                                materialName = chosenEntry.name
                                materialValue = materialEnums[materialName] or fallbackMaterial
                            elseif solidOccupancy > 0 then
                                materialName = fallbackEntry.name
                                materialValue = fallbackMaterial
                            end

                            if caveStrength > 0 and solidOccupancy > 0 and
                                surfaceY - cellBottom > 24 then
                                local worldX = minX + (pixelX - 0.5) * 4
                                local worldZ = minZ + (pixelZ - 0.5) * 4
                                local worldY = cellBottom + 2
                                local caveField = math.abs(math.noise(
                                    worldX * 0.0018,
                                    worldY * 0.0018,
                                    worldZ * 0.0018
                                ))
                                local caveGate = math.noise(
                                    worldX * 0.00055 + 14,
                                    worldY * 0.00055,
                                    worldZ * 0.00055 - 8
                                )
                                if caveField < caveStrength * 0.35 and caveGate > -0.05 then
                                    solidOccupancy = 0
                                end
                            end

                            -- Liquid fills only the part of this voxel above the
                            -- terrain surface and below sea level. This handles a
                            -- cell shared by solid ground and water correctly.
                            local liquidBottom = math.max(cellBottom, surfaceY)
                            local liquidTop = math.min(cellTop, seaLevel)
                            local waterOccupancy = math.clamp((liquidTop - liquidBottom) / 4, 0, 1)

                            if useMaterialSlots then
                                matY[localZ] = (materialName == "Air") and 0 or
                                    (materialSlots[materialName] or materialSlots.Rock or 2)
                            else
                                matY[localZ] = (solidOccupancy > 0) and materialValue or airMaterial
                            end
                            occY[localZ] = solidOccupancy
                            liquidY[localZ] = waterOccupancy
                        end
                        matX[localY] = matY
                        occX[localY] = occY
                        liquidX[localY] = liquidY
                    end
                    solidMaterials[localX] = matX
                    solidOccupancies[localX] = occX
                    liquidOccupancies[localX] = liquidX
                end

                local x0 = minX + (xStart - 1) * 4
                local z0 = minZ + (zStart - 1) * 4
                local y0 = yMin + yStart * 4
                local region = Region3.new(
                    Vector3.new(x0, y0, z0),
                    Vector3.new(x0 + sizeX * 4, y0 + sizeY * 4, z0 + sizeZ * 4)
                )
                local channels
                if useMaterialSlots then
                    channels = {
                        SolidMaterialIndex = solidMaterials,
                        SolidOccupancy = solidOccupancies,
                        LiquidOccupancy = liquidOccupancies
                    }
                else
                    channels = {
                        SolidMaterial = solidMaterials,
                        SolidOccupancy = solidOccupancies,
                        LiquidOccupancy = liquidOccupancies
                    }
                end
                local ok, err = pcall(function()
                    Terrain:WriteVoxelChannels(region, 4, channels)
                end)
                if not ok then
                    error("Terrain:WriteVoxelChannels failed: " .. tostring(err))
                end
                completedWrites += 1
                importWriteCount = completedWrites
                setStatus(string.format("Writing voxel Terrain: %d/%d chunks (%.1f%%)", completedWrites, totalWrites, completedWrites / totalWrites * 100))
                task.wait()
            end
        end
    end

    local verified, sampleCount = validateVoxelReadback(
        data, columns, minX, minZ, yMin, yCells,
        fallbackEntry, rockEntry, seaLevel, useMaterialSlots, materialSlots
    )
    local elapsed = os.clock() - startClock
    setStatus(string.format(
        "Finished voxel import: %d × %d columns, %d vertical cells, %d writes in %.1fs. Read-back verified %d/%d unique samples.",
        data.width, data.depth, yCells, completedWrites, elapsed, verified, sampleCount
    ))
end

importButton.Activated:Connect(function()
    if importing then
        return
    end
    local ok, files = pcall(function()
        return StudioService:PromptImportFilesAsync({"raw16", "raw24", "json"})
    end)
    if not ok then
        setStatus("File import failed: " .. tostring(files))
        return
    end
    if not files or #files == 0 then
        setStatus("No files selected.")
        return
    end
    local success, prepared = pcall(prepareFiles, files)
    if not success then
        imported = nil
        setStatus(tostring(prepared))
        return
    end
    imported = prepared
    setStatus(string.format(
        "Loaded %d × %d pixels (%d × %d studs). Ready for voxel import.",
        prepared.width, prepared.depth,
        prepared.metadata.width_studs, prepared.metadata.depth_studs
    ))
end)

buildButton.Activated:Connect(function()
    if importing then
        return
    end
    if not imported then
        setStatus("Select a tile package first.")
        return
    end
    local caveStrength = tonumber(caveInput.Text) or 0
    local foundationDepth = tonumber(foundationInput.Text) or 64
    caveStrength = math.clamp(caveStrength, 0, 0.20)
    foundationDepth = math.clamp(foundationDepth, 0, 2048)
    if foundationDepth % 4 ~= 0 then
        setStatus("Foundation depth must be divisible by 4 studs.")
        return
    end
    importing = true
    cancelRequested = false
    buildButton.Active = false
    importButton.Active = false
    importWriteCount = 0
    importCancelled = false
    local recording = ChangeHistoryService:TryBeginRecording(
        "RBLXTerrainStudioVoxelImport",
        "Import Roblox Terrain Tile"
    )
    if not recording then
        importing = false
        buildButton.Active = true
        importButton.Active = true
        setStatus("Could not start a Studio undo recording. No terrain was written.")
        return
    end

    local ok, err = pcall(buildVoxelTile, imported, caveStrength, foundationDepth)
    local finishOperation = importWriteCount > 0
        and Enum.FinishRecordingOperation.Commit
        or Enum.FinishRecordingOperation.Cancel
    local finishOk, finishError = pcall(function()
        ChangeHistoryService:FinishRecording(recording, finishOperation)
    end)
    if not finishOk then
        setStatus("Terrain write finished, but Studio could not finalize its undo record: " .. tostring(finishError))
    elseif not ok then
        setStatus("Voxel import failed after " .. tostring(importWriteCount) .. " write(s): " .. tostring(err) ..
            ". Use one Undo to revert any partial changes.")
    elseif importCancelled then
        -- buildVoxelTile already set the partial-cancel status.
    end
    importing = false
    buildButton.Active = true
    importButton.Active = true
end)

cancelButton.Activated:Connect(function()
    if importing then
        cancelRequested = true
        setStatus("Cancellation requested; stopping after the current voxel write.")
    end
end)

toggleButton.Click:Connect(function()
    widget.Enabled = not widget.Enabled
end)
