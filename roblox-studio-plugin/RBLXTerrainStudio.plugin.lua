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
    "Import a single tile's raw data files from the same folder. The native Studio Heightmap Importer remains the recommended route for very large maps.",
    56,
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
    for _, material in ipairs(paletteData.materials) do
        if type(material.rgb) == "table" and #material.rgb == 3 then
            local key = string.format("%d,%d,%d", material.rgb[1], material.rgb[2], material.rgb[3])
            byColor[key] = material
            byName[material.name] = material
        end
    end
    if not byName.Grass and not byName.Ground then
        error("Palette needs a Grass or Ground material")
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
    if not width or not depth or width < 2 or depth < 2 then
        error("Heightmap metadata has invalid sample dimensions")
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

    local slots = {}
    local reserved = {}
    for name in pairs(usedNames) do
        local entry = data.byName[name]
        if entry and entry.slot_index then
            local slot = tonumber(entry.slot_index)
            if slot < 2 or slot > 63 or reserved[slot] then
                error("Invalid or duplicated Expanded Terrain slot for " .. name)
            end
            reserved[slot] = true
            slots[name] = slot
        end
    end

    local nextSlot = 2
    for name in pairs(usedNames) do
        if name ~= "Air" and name ~= "Water" and not slots[name] then
            while reserved[nextSlot] and nextSlot <= 63 do
                nextSlot += 1
            end
            if nextSlot > 63 then
                error("This tile uses more than 62 distinct terrain material slots")
            end
            slots[name] = nextSlot
            reserved[nextSlot] = true
            nextSlot += 1
        end
    end

    for name, slot in pairs(slots) do
        local entry = data.byName[name]
        local base = enumMaterial({ enum = entry.base_material or entry.enum }, Enum.Material.Grass)
        local rgb = entry.rgb
        local variant = tostring(entry.material_variant or "")
        local ok, err = pcall(function()
            Terrain:SetMaterialSlot(slot, base, variant, Color3.fromRGB(rgb[1], rgb[2], rgb[3]))
        end)
        if not ok then
            error("Could not set Expanded Terrain material slot " .. tostring(slot) ..
                " for " .. name .. ": " .. tostring(err) ..
                ". Enable Expanded Terrain for this place and retry.")
        end
    end
    return true, slots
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
    usedNames.Rock = true
    local fallbackEntry = data.byName.Ground or data.byName.Grass
    usedNames[fallbackEntry.name] = true
    local useMaterialSlots, materialSlots = prepareMaterialSlots(data, usedNames)
    local fallbackMaterial = enumMaterial(fallbackEntry, Enum.Material.Ground)
    local rockMaterial = enumMaterial(data.byName.Rock, Enum.Material.Rock)
    local airMaterial = Enum.Material.Air
    local materialEnums = { Rock = rockMaterial }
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
                    setStatus("Import cancelled. Completed writes remain in Terrain; use Undo to revert.")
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
                                -- solid material. Use a plausible seabed material.
                                chosenEntry = data.byName.Mud or data.byName.Sand or fallbackEntry
                            end
                            local materialName = "Air"
                            local materialValue = airMaterial
                            if solidOccupancy > 0 and (surfaceY - cellBottom) > 8 then
                                materialName = "Rock"
                                materialValue = rockMaterial
                            elseif chosenEntry and chosenEntry.name ~= "Water" and chosenEntry.name ~= "Air" then
                                materialName = chosenEntry.name
                                materialValue = materialEnums[materialName] or fallbackMaterial
                            elseif solidOccupancy > 0 then
                                materialName = "Ground"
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
                setStatus(string.format("Writing voxel Terrain: %d/%d chunks (%.1f%%)", completedWrites, totalWrites, completedWrites / totalWrites * 100))
                task.wait()
            end
        end
    end

    local elapsed = os.clock() - startClock
    setStatus(string.format(
        "Finished voxel import: %d × %d columns, %d vertical cells, %d writes in %.1fs.",
        data.width, data.depth, yCells, completedWrites, elapsed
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
    ChangeHistoryService:SetWaypoint("Before RBLX Terrain Studio voxel import")
    local ok, err = pcall(buildVoxelTile, imported, caveStrength, foundationDepth)
    if ok then
        ChangeHistoryService:SetWaypoint("After RBLX Terrain Studio voxel import")
    else
        setStatus("Voxel import failed: " .. tostring(err))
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
