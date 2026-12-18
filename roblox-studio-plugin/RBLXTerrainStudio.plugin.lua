-- SPDX-License-Identifier: MIT
-- RBLX Terrain Studio companion plugin for Roblox Studio.
-- Import the tile's raw height/material/biome streams, metadata, palette and geology sidecar.
-- Legacy four-file packages remain supported; Biome.raw8 and Geology.json are optional as a pair.

local ChangeHistoryService = game:GetService("ChangeHistoryService")
local AssetService = game:GetService("AssetService")
local HttpService = game:GetService("HttpService")
local CollectionService = game:GetService("CollectionService")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local StarterPlayer = game:GetService("StarterPlayer")
local StudioService = game:GetService("StudioService")
local ServerStorage = game:GetService("ServerStorage")
local ServerScriptService = game:GetService("ServerScriptService")
local Terrain = workspace.Terrain

-- These limits are shared with the Blender package exporter.
local MAX_ENVIRONMENT_INSTANCES_PER_TILE = 50000
local MAX_MESH_CHUNKS = 1000
local MAX_COLLISION_PIECES_PER_CHUNK = 128
local MAX_VOXEL_CAVE_SEGMENTS = 96
local MAX_VOXEL_CAVE_CHAMBERS = 64
local MAX_VOXEL_OVERHANGS = 48
local MAX_MESH_PACKAGE_BYTES = 128 * 1024 * 1024
local MAX_MESH_PACKAGE_TEXTURE_BYTES = 64 * 1024 * 1024
local MAX_TERRAIN_VOXELS_PER_CALL = 4194304
local MAX_TERRAIN_VOXELS_PER_WRITE = 1000000
local MAX_TERRAIN_PREFLIGHT_VOXELS = 4194304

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
    460,
    900,
    340,
    560
)
local widget = plugin:CreateDockWidgetPluginGui("RBLXTerrainStudioWidget", widgetInfo)
widget.Title = "RBLX Terrain Studio"

local root = Instance.new("ScrollingFrame")
root.Name = "Root"
root.BackgroundColor3 = Color3.fromRGB(30, 32, 36)
root.BorderSizePixel = 0
root.Size = UDim2.fromScale(1, 1)
root.CanvasSize = UDim2.new(0, 0, 0, 0)
root.AutomaticCanvasSize = Enum.AutomaticSize.Y
root.ScrollingDirection = Enum.ScrollingDirection.Y
root.ScrollBarThickness = 8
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
    "Load one tile's terrain package: Height.raw16, Colormap.raw24, Height.json, palette.json, Biome.raw8 and Geology.json. Optionally include Instances.json for environment placement. Generate parametric reference templates or supply authored production Models/BaseParts in ServerStorage/RBLXTerrainAssets.",
    124,
    1
)
local importButton = makeButton("1. Select tile package files", 2)
local caveInput = makeInput("Legacy noise cave strength (old packages only)", "0.00", 3)
local foundationInput = makeInput("Solid foundation below sea level (studs)", "64", 4)
local overhangInput = makeInput("Overhang geometry scale (0 disables, 1 = full)", "1.00", 5)
local buildButton = makeButton("2. Write voxel Terrain", 6)
local cancelButton = makeButton("Cancel current import", 7)
cancelButton.BackgroundColor3 = Color3.fromRGB(115, 66, 58)
local environmentButton = makeButton("3. Place environment instances", 8)
environmentButton.Active = false
local generateAssetsButton = makeButton("4. Generate procedural environment assets", 9)
local meshHelpLabel = makeLabel(
    "Mesh route: export MeshPackage.json and every referenced .meshbin/.rgba file, then select them here. Published experiences must enable Mesh / Image APIs in Experience Settings > Security (or Creator Dashboard > Configure > Settings). The experience owner must own or have access to the referenced assets.",
    116,
    10
)
local selectMeshButton = makeButton("5. Select mesh chunk package files", 11)
local meshLodInput = makeInput("Legacy package LOD tier (v1 only)", "0", 12)
local meshCollisionInput = makeInput("Build volumetric collision? (true/false)", "true", 13)
local meshCollisionFidelityInput = makeInput("Collision fidelity (Box / Hull / Default / PreciseConvexDecomposition)", "Default", 14)
local meshBatchInput = makeInput("Chunk creation batch size (1-8)", "2", 15)
local placeMeshButton = makeButton("6. Place mesh chunks with dynamic LOD", 16)
placeMeshButton.Active = false
local assetNameInput = makeInput("Published mesh asset name prefix", "RBLX Terrain", 17)
local assetCreatorTypeInput = makeInput("Asset creator type (User / Group)", "User", 18)
local assetCreatorIdInput = makeInput("Creator ID (blank = logged-in user)", "", 19)
local publishMeshButton = makeButton("7. Publish/update persistent mesh assets", 20)
publishMeshButton.Active = false
local meshAssetHelpLabel = makeLabel(
    "Publishing is separate from runtime Mesh / Image API access. Local plugins need File > Studio Settings > Advanced > Allow Local Plugins To Create Assets. Creator Store plugins need the one-time permission in Plugins > Manage Plugins. The selected user/group must own the assets or grant upload/edit access.",
    116,
    21
)
local statusLabel = makeLabel("No tile loaded.", 64, 22)
local worldHandoffButton = makeButton("Import complete world from StudioHandoff.json", 23)
local publishEnvironmentLodButton = makeButton("8. Publish custom environment LOD assets", 24)
local environmentLodHelpLabel = makeLabel("Publish each authored LOD0/1/2 group as a separate plain Roblox Model asset. Add an optional simplified RBLXTerrainCollision Model to each template for persistent physics while render LODs unload; without it, hidden LOD0 remains as the collision proxy. Publishing requires File > Studio Settings > Advanced > Allow Local Plugins To Create Assets (or the Creator Store plugin's Asset Creation permission). Assets must be owned by/shared with the experience creator, or public third-party loading must be enabled in Experience Settings. Sandboxed client scripts also need the LoadUnownedAsset capability.", 92, 25)

local imported = nil
local importedMesh = nil
local cancelRequested = false
local importing = false
local importWriteCount = 0
local importCancelled = false
local environmentWriteCount = 0
local meshWriteCount = 0

local function setStatus(message)
    statusLabel.Text = message
end

local function fileContentsByName(files, fileAliases)
    local result = {}
    for _, file in ipairs(files) do
        if file:IsA("File") then
            if result[file.Name] ~= nil then
                error("Duplicate selected file name: " .. file.Name)
            end
            result[file.Name] = file:GetBinaryContents()
        end
    end
    for logicalName, selectedName in pairs(fileAliases or {}) do
        local contents = result[selectedName]
        if contents == nil then
            error("Studio handoff dependency is missing: " .. tostring(selectedName))
        end
        result[logicalName] = contents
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

local function meshIsFinite(value)
    return type(value) == "number" and value == value and value ~= math.huge and value ~= -math.huge
end

local function meshBinaryInfo(bytes, label)
    if type(bytes) ~= "string" or #bytes < 20 then
        error(label .. " is missing or shorter than its 20-byte header")
    end
    local data = buffer.fromstring(bytes)
    local magic = buffer.readstring(data, 0, 8)
    local version = buffer.readu32(data, 8)
    local vertexCount = buffer.readu32(data, 12)
    local triangleCount = buffer.readu32(data, 16)
    if magic ~= "RBLXMESH" or (version ~= 1 and version ~= 2) then
        error(label .. " has an unsupported binary signature or version")
    end
    local vertexStride = version == 2 and 23 or 15
    if vertexCount < 3 or vertexCount > 30000 or triangleCount < 1 or triangleCount > 19998 then
        error(label .. " exceeds the mesh vertex or triangle safety limit")
    end
    local expectedBytes = 20 + vertexCount * vertexStride + triangleCount * 12
    if #bytes ~= expectedBytes then
        error(label .. " byte length does not match the header counts")
    end
    for index = 0, vertexCount - 1 do
        local offset = 20 + index * vertexStride
        local x = buffer.readf32(data, offset)
        local y = buffer.readf32(data, offset + 4)
        local z = buffer.readf32(data, offset + 8)
        if not meshIsFinite(x) or not meshIsFinite(y) or not meshIsFinite(z) or
            math.abs(x) > 32768 or math.abs(y) > 32768 or math.abs(z) > 32768 then
            error(label .. " contains a non-finite or out-of-range vertex")
        end
        if version == 2 then
            local u = buffer.readf32(data, offset + 15)
            local v = buffer.readf32(data, offset + 19)
            if not meshIsFinite(u) or not meshIsFinite(v) or u < 0 or u > 1 or v < 0 or v > 1 then
                error(label .. " contains invalid normalized UV coordinates")
            end
        end
    end
    local triangleOffset = 20 + vertexCount * vertexStride
    for index = 0, triangleCount - 1 do
        local offset = triangleOffset + index * 12
        local a = buffer.readu32(data, offset)
        local b = buffer.readu32(data, offset + 4)
        local c = buffer.readu32(data, offset + 8)
        if a >= vertexCount or b >= vertexCount or c >= vertexCount or
            a == b or b == c or a == c then
            error(label .. " contains an invalid triangle index")
        end
    end
    return {
        version = version,
        vertex_stride = vertexStride,
        vertex_count = vertexCount,
        triangle_count = triangleCount,
        byte_count = expectedBytes,
    }
end

local function prepareMeshPackage(files, fileAliases)
    local byName = {}
    local totalPackageBytes = 0
    local totalTextureBytes = 0
    for _, file in ipairs(files) do
        if file:IsA("File") then
            if byName[file.Name] then
                error("Duplicate mesh package file name: " .. file.Name)
            end
            local contents = file:GetBinaryContents()
            totalPackageBytes += #contents
            if totalPackageBytes > MAX_MESH_PACKAGE_BYTES then
                error("Selected mesh package exceeds the 128 MiB package payload budget; export fewer chunks per package.")
            end
            if string.lower(file.Name):match("%.rgba$") then
                totalTextureBytes += #contents
                if totalTextureBytes > MAX_MESH_PACKAGE_TEXTURE_BYTES then
                    error("Selected RGBA texture sidecars exceed the 64 MiB texture budget; reduce texture resolution or split the package.")
                end
            end
            byName[file.Name] = contents
        end
    end
    for logicalName, selectedName in pairs(fileAliases or {}) do
        local contents = byName[selectedName]
        if contents == nil then
            error("Studio handoff mesh dependency is missing: " .. tostring(selectedName))
        end
        byName[logicalName] = contents
    end
    local manifest = decodeJson(byName["MeshPackage.json"], "MeshPackage.json")
    if type(manifest) ~= "table" or
        manifest.format ~= "RBLX Terrain Studio Mesh Chunk Package" or
        (manifest.format_version ~= 1 and manifest.format_version ~= 2 and manifest.format_version ~= 3) or
        type(manifest.source_name) ~= "string" or manifest.source_name == "" or
        type(manifest.chunks) ~= "table" or #manifest.chunks < 1 or #manifest.chunks > MAX_MESH_CHUNKS or
        manifest.chunk_count ~= #manifest.chunks or
        type(manifest.lod) ~= "table" or type(manifest.lod.enabled) ~= "boolean" or
        type(manifest.collision) ~= "table" or type(manifest.collision.enabled) ~= "boolean" or
        type(manifest.render) ~= "table" then
        error("MeshPackage.json has an unsupported or incomplete manifest")
    end
    if manifest.render.fidelity ~= "PERFORMANCE" and manifest.render.fidelity ~= "AUTOMATIC" then
        error("MeshPackage.json has an unsupported render fidelity")
    end
    if manifest.lod.enabled and (type(manifest.lod.distance_tiers) ~= "table" or #manifest.lod.distance_tiers ~= 3) then
        error("MeshPackage.json must contain all three LOD tiers when LOD is enabled")
    end
    if manifest.format_version >= 2 and manifest.lod.enabled then
        local switching = manifest.lod.distance_switching
        local medium = type(switching) == "table" and tonumber(switching.medium_distance_studs) or nil
        local low = type(switching) == "table" and tonumber(switching.low_distance_studs) or nil
        local hysteresis = type(switching) == "table" and tonumber(switching.hysteresis_studs) or nil
        local interval = type(switching) == "table" and tonumber(switching.update_interval_seconds or 0.2) or nil
        if not meshIsFinite(medium) or not meshIsFinite(low) or not meshIsFinite(hysteresis) or
            not meshIsFinite(interval) or medium <= 0 or low <= medium or hysteresis < 0 or
            interval < 0.05 or interval > 2.0 then
            error("MeshPackage.json has invalid dynamic LOD distance settings")
        end
    end
    if type(manifest.render.cast_shadows) ~= "boolean" then
        error("MeshPackage.json has an invalid cast_shadows setting")
    end
    if manifest.collision.enabled then
        if manifest.format_version >= 2 then
            local voxelSize = tonumber(
                manifest.collision.requested_voxel_size_studs or manifest.collision.voxel_size_studs
            )
            local bottomDepth = tonumber(manifest.collision.bottom_depth_studs)
            if not meshIsFinite(voxelSize) or voxelSize < 4 or voxelSize > 128 or
                not meshIsFinite(bottomDepth) or bottomDepth < 16 or bottomDepth > 4096 then
                error("MeshPackage.json has invalid volumetric collision resolution or depth")
            end
        end
        local stride = tonumber(manifest.collision.stride)
        local allowedFidelity = {
            BOX = true,
            HULL = true,
            DEFAULT = true,
            PRECISECONVEXDECOMPOSITION = true,
            TUNABLE = true,
        }
        local fidelity = string.upper(string.gsub(tostring(manifest.collision.fidelity), "[^%w]", ""))
        local precision = tonumber(manifest.collision.precision) or 0.78
        if not stride or stride % 1 ~= 0 or stride < 2 or stride > 8 or not allowedFidelity[fidelity] then
            error("MeshPackage.json has invalid collision stride or fidelity settings")
        end
        if fidelity == "TUNABLE" and (
            not meshIsFinite(precision) or precision < 0 or precision > 1
        ) then
            error("MeshPackage.json has invalid Tunable collision precision; expected a value from 0 to 1")
        end
    end

    local usedFiles = {}
    local binaryInfo = {}
    local textureInfo = {}
    local pbrTextureInfo = {}
    local seenIds = {}
    local requiredTiers = manifest.lod.enabled and {0, 1, 2} or {0}
    local function validateFile(entry, fileKind, chunkId)
        if type(entry) ~= "table" or type(entry.file) ~= "string" or entry.file == "" or
            string.find(entry.file, "[/\\]") or entry.file == "." or entry.file == ".." then
            error("Mesh chunk " .. tostring(chunkId) .. " has an invalid " .. fileKind .. " file name")
        end
        if usedFiles[entry.file] then
            error("Mesh package references the same binary file more than once: " .. entry.file)
        end
        usedFiles[entry.file] = true
        local bytes = byName[entry.file]
        if not bytes then
            error("Missing mesh chunk payload: " .. entry.file)
        end
        if #bytes > 2000000 then
            error(entry.file .. " exceeds the 2 MB per-chunk safety cap")
        end
        local info = meshBinaryInfo(bytes, entry.file)
        if info.vertex_count ~= entry.vertex_count or info.triangle_count ~= entry.triangle_count then
            error(entry.file .. " counts do not match MeshPackage.json")
        end
        if manifest.format_version >= 3 then
            local expectedVersion = fileKind:match("^LOD") and 2 or 1
            if info.version ~= expectedVersion then
                error(entry.file .. " uses binary version " .. tostring(info.version) ..
                    " but " .. fileKind .. " requires version " .. tostring(expectedVersion))
            end
        end
        binaryInfo[entry.file] = {bytes = bytes, info = info}
    end

    for _, chunk in ipairs(manifest.chunks) do
        if type(chunk) ~= "table" or type(chunk.id) ~= "number" or chunk.id % 1 ~= 0 or
            chunk.id < 0 or chunk.id >= manifest.chunk_count or seenIds[chunk.id] or
            type(chunk.name) ~= "string" or chunk.name == "" or
            type(chunk.origin) ~= "table" or #chunk.origin ~= 3 or
            type(chunk.bounds) ~= "table" or #chunk.bounds ~= 6 or
            type(chunk.lods) ~= "table" then
            error("MeshPackage.json contains an invalid or duplicate chunk descriptor")
        end
        seenIds[chunk.id] = true
        if chunk.water ~= nil then
            local water = chunk.water
            local allowedMaterials = {Glass = true, Grass = true, SmoothPlastic = true}
            local transparency = type(water) == "table" and tonumber(water.transparency) or nil
            local reflectance = type(water) == "table" and tonumber(water.reflectance) or nil
            local basinId = type(water) == "table" and tonumber(water.basin_id) or nil
            local streamOrder = type(water) == "table" and tonumber(water.stream_order) or nil
            local materialName = type(water) == "table" and tostring(water.material or "") or ""
            if type(water) ~= "table" or type(water.is_water) ~= "boolean" or
                type(water.kind) ~= "string" or water.kind == "" or
                not allowedMaterials[materialName] or
                not meshIsFinite(transparency) or transparency < 0 or transparency > 0.8 or
                not meshIsFinite(reflectance) or reflectance < 0 or reflectance > 1 or
                type(water.can_collide) ~= "boolean" or
                type(water.cast_shadows) ~= "boolean" or
                not meshIsFinite(basinId) or basinId < 0 or basinId % 1 ~= 0 or
                not meshIsFinite(streamOrder) or streamOrder < 0 or streamOrder % 1 ~= 0 then
                error("Mesh chunk " .. tostring(chunk.id) .. " has invalid water appearance or routing metadata")
            end
            for _, field in ipairs({"reach_id", "source_lake"}) do
                if water[field] ~= nil and type(water[field]) ~= "string" then
                    error("Mesh chunk " .. tostring(chunk.id) .. " has an invalid water " .. field)
                end
            end
            if water.drop_studs ~= nil then
                local drop = tonumber(water.drop_studs)
                if not meshIsFinite(drop) or drop < 0 then
                    error("Mesh chunk " .. tostring(chunk.id) .. " has an invalid waterfall drop")
                end
            end
        end
        for _, coordinate in ipairs(chunk.origin) do
            if type(coordinate) ~= "number" or not meshIsFinite(coordinate) then
                error("Mesh chunk origin must contain finite coordinates")
            end
        end
        for _, coordinate in ipairs(chunk.bounds) do
            if type(coordinate) ~= "number" or not meshIsFinite(coordinate) then
                error("Mesh chunk bounds must contain finite coordinates")
            end
        end
        if chunk.bounds[1] > chunk.bounds[4] or chunk.bounds[2] > chunk.bounds[5] or
            chunk.bounds[3] > chunk.bounds[6] or
            chunk.bounds[4] - chunk.bounds[1] > 2048.1 or
            chunk.bounds[6] - chunk.bounds[3] > 2048.1 then
            error("Mesh chunk bounds are inverted or exceed the 2,048-stud horizontal size limit")
        end
        for _, tier in ipairs(requiredTiers) do
            validateFile(chunk.lods[tostring(tier)], "LOD" .. tostring(tier), chunk.id)
        end
        if manifest.format_version >= 3 then
            local texture = chunk.texture
            if type(texture) ~= "table" or type(texture.file) ~= "string" or texture.file == "" or
                string.find(texture.file, "[/\\]") or texture.file == "." or texture.file == ".." or
                usedFiles[texture.file] then
                error("Mesh chunk " .. tostring(chunk.id) .. " has an invalid or duplicate texture file")
            end
            local textureWidth, textureHeight = tonumber(texture.width), tonumber(texture.height)
            local textureBytes = byName[texture.file]
            if not textureWidth or not textureHeight or textureWidth % 1 ~= 0 or textureHeight % 1 ~= 0 or
                textureWidth < 2 or textureHeight < 2 or textureWidth > 256 or textureHeight > 256 or
                texture.format ~= "RGBA8" or texture.origin ~= "top-left" or
                type(textureBytes) ~= "string" or #textureBytes ~= textureWidth * textureHeight * 4 or
                tonumber(texture.bytes) ~= #textureBytes then
                error("Mesh chunk " .. tostring(chunk.id) .. " has an invalid RGBA8 texture sidecar")
            end
            usedFiles[texture.file] = true
            textureInfo[chunk.id] = {
                bytes = textureBytes,
                width = textureWidth,
                height = textureHeight,
                file = texture.file,
            }
            if chunk.pbr ~= nil then
                if type(chunk.pbr) ~= "table" or type(chunk.pbr.maps) ~= "table" or
                    chunk.pbr.normal_encoding ~= "Roblox tangent-space RGB; neutral=(127,127,255)" then
                    error("Mesh chunk " .. tostring(chunk.id) .. " has invalid PBR map metadata")
                end
                local maps = {}
                for _, mapName in ipairs({"normal", "roughness", "metalness"}) do
                    local map = chunk.pbr.maps[mapName]
                    if type(map) ~= "table" or type(map.file) ~= "string" or map.file == "" or
                        string.find(map.file, "[/\\]") or map.file == "." or map.file == ".." or
                        usedFiles[map.file] then
                        error("Mesh chunk " .. tostring(chunk.id) .. " has an invalid " .. mapName .. " map file")
                    end
                    local mapWidth, mapHeight = tonumber(map.width), tonumber(map.height)
                    local mapBytes = byName[map.file]
                    if mapWidth ~= textureWidth or mapHeight ~= textureHeight or
                        map.format ~= "RGBA8" or map.origin ~= "top-left" or
                        type(mapBytes) ~= "string" or #mapBytes ~= mapWidth * mapHeight * 4 or
                        tonumber(map.bytes) ~= #mapBytes then
                        error("Mesh chunk " .. tostring(chunk.id) .. " has an invalid or unaligned " .. mapName .. " PBR sidecar")
                    end
                    usedFiles[map.file] = true
                    maps[mapName] = {
                        bytes = mapBytes,
                        width = mapWidth,
                        height = mapHeight,
                        file = map.file,
                    }
                end
                pbrTextureInfo[chunk.id] = maps
            end
        end
        if manifest.collision.enabled then
            if manifest.format_version >= 2 then
                if type(chunk.collision) ~= "table" then
                    error("Mesh chunk " .. tostring(chunk.id) .. " is missing its volumetric collision record")
                end
                local chunkVoxelSize = tonumber(chunk.collision.voxel_size_studs)
                if not meshIsFinite(chunkVoxelSize) or chunkVoxelSize < 4 or chunkVoxelSize > 128 or
                    type(chunk.collision.pieces) ~= "table" or #chunk.collision.pieces < 1 or
                    #chunk.collision.pieces > MAX_COLLISION_PIECES_PER_CHUNK or chunk.collision.piece_count ~= #chunk.collision.pieces then
                    error("Mesh chunk " .. tostring(chunk.id) .. " has invalid volumetric collision settings or pieces")
                end
                for pieceIndex, piece in ipairs(chunk.collision.pieces) do
                    validateFile(piece, "collision volume piece " .. tostring(pieceIndex), chunk.id)
                end
            else
                validateFile(chunk.collision, "collision", chunk.id)
            end
        end
    end
    return {
        manifest = manifest,
        binaries = binaryInfo,
        textures = textureInfo,
        pbr_textures = pbrTextureInfo,
        package_name = string.gsub(manifest.source_name, "[^%w_%-]", "_"),
    }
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

local function prepareFiles(files, fileAliases)
    local byName = fileContentsByName(files, fileAliases)
    local heightBytes = byName["Height.raw16"]
    local colorBytes = byName["Colormap.raw24"]
    local metadataBytes = byName["Height.json"]
    local paletteBytes = byName["palette.json"]
    local biomeBytes = byName["Biome.raw8"]
    local geologyBytes = byName["Geology.json"]
    local instancesBytes = byName["Instances.json"]
    if not heightBytes or not colorBytes or not metadataBytes or not paletteBytes then
        error("Select Height.raw16, Colormap.raw24, Height.json, and palette.json from one tile folder")
    end
    if (biomeBytes and not geologyBytes) or (geologyBytes and not biomeBytes) then
        error("Biome.raw8 and Geology.json must be selected together; re-export the tile package")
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
    local geology = nil
    if biomeBytes and geologyBytes then
        if #biomeBytes ~= width * depth then
            error("Biome.raw8 byte count does not match metadata dimensions")
        end
        geology = decodeJson(geologyBytes, "Geology.json")
        if tonumber(geology.format_version) ~= 1 or
            type(geology.biome_id_map) ~= "table" or
            type(geology.strata_profiles) ~= "table" or
            type(geology.cave_segments) ~= "table" or
            type(geology.cave_chambers) ~= "table" or
            type(geology.overhangs) ~= "table" then
            error("Geology.json has an unsupported or incomplete feature schema")
        end
        if #geology.cave_segments > MAX_VOXEL_CAVE_SEGMENTS or
            #geology.cave_chambers > MAX_VOXEL_CAVE_CHAMBERS or
            #geology.overhangs > MAX_VOXEL_OVERHANGS then
            error("Geology.json exceeds the supported cave or overhang feature limits")
        end
        for index = 1, #biomeBytes do
            local biomeId = string.byte(biomeBytes, index)
            if not geology.biome_id_map[tostring(biomeId)] then
                error("Biome.raw8 contains an ID absent from Geology.json at sample " .. tostring(index))
            end
        end
        for biomeId, biomeName in pairs(geology.biome_id_map) do
            if type(biomeName) ~= "string" or type(geology.strata_profiles[biomeName]) ~= "table" then
                error("Geology.json is missing a valid strata profile for biome ID " .. tostring(biomeId))
            end
        end
    end
    local environment = nil
    if instancesBytes then
        environment = decodeJson(instancesBytes, "Instances.json")
        local environmentVersion = tonumber(environment.format_version)
        if (environmentVersion ~= 1 and environmentVersion ~= 2) or
            type(environment.instances) ~= "table" or
            type(environment.tile) ~= "table" or
            type(environment.generation) ~= "table" or
            type(environment.generation.counts) ~= "table" or
            type(environment.asset_library) ~= "table" or
            type(environment.asset_library.asset_keys) ~= "table" then
            error("Instances.json has an unsupported or incomplete environment schema")
        end
        if #environment.instances > MAX_ENVIRONMENT_INSTANCES_PER_TILE then
            error("Instances.json exceeds the Studio companion limit of 50,000 placements per tile")
        end
        if environmentVersion == 2 then
            local collision = environment.generation.collision
            local ecology = environment.generation.ecology
            local lod = environment.generation.lod
            local margin = type(collision) == "table" and tonumber(collision.margin_studs) or nil
            local years = type(ecology) == "table" and tonumber(ecology.simulation_years) or nil
            if type(collision) ~= "table" or type(ecology) ~= "table" or type(lod) ~= "table" or
                type(collision.enabled) ~= "boolean" or type(ecology.enabled) ~= "boolean" or
                type(lod.enabled) ~= "boolean" or not margin or margin < 0 or margin > 8 or
                not years or years < 0 or years > 300 or years % 1 ~= 0 then
                error("Instances.json v2 has invalid collision, ecology or LOD settings")
            end
            local customMedium = lod.custom_medium_distance_studs
            local customLow = lod.custom_low_distance_studs
            local customHysteresis = lod.custom_hysteresis_studs
            local hasCustomThresholds = customMedium ~= nil or customLow ~= nil or customHysteresis ~= nil
            if hasCustomThresholds then
                customMedium = tonumber(customMedium)
                customLow = tonumber(customLow)
                customHysteresis = tonumber(customHysteresis)
                local convention = lod.custom_template_lod_convention
                if not meshIsFinite(customMedium) or customMedium < 50 or
                    not meshIsFinite(customLow) or customLow <= customMedium + (customHysteresis or 0) * 2 or
                    customLow > 10000 or not meshIsFinite(customHysteresis) or
                    customHysteresis < 5 or customHysteresis > 500 or
                    type(convention) ~= "table" or #convention ~= 3 or
                    convention[1] ~= "RBLXTerrainLOD0" or
                    convention[2] ~= "RBLXTerrainLOD1" or
                    convention[3] ~= "RBLXTerrainLOD2" then
                    error("Instances.json has invalid custom environment LOD thresholds or template convention")
                end
            end
            local optionalEcologyRanges = {
                soil_fertility = {0, 1},
                seasonal_climate_variability = {0, 1},
                seed_dispersal_probability = {0, 1},
                seed_dispersal_distance_studs = {8, 64},
                seed_dispersal_generations = {1, 4},
                fire_return_interval_years = {0, 1000},
            }
            for field, bounds in pairs(optionalEcologyRanges) do
                if ecology[field] ~= nil then
                    local value = tonumber(ecology[field])
                    if not meshIsFinite(value) or value < bounds[1] or value > bounds[2] then
                        error("Instances.json has an invalid ecology setting: " .. field)
                    end
                end
            end
            for _, field in ipairs({"seed_dispersal_enabled"}) do
                if ecology[field] ~= nil and type(ecology[field]) ~= "boolean" then
                    error("Instances.json ecology setting must be boolean: " .. field)
                end
            end
        end
        local tile = environment.tile
        local tileOriginX = tonumber(metadata.tile_origin_x_studs)
        local tileOriginZ = tonumber(metadata.tile_origin_z_studs)
        local tileWidth = tonumber(metadata.width_studs)
        local tileDepth = tonumber(metadata.depth_studs)
        if not tileOriginX or not tileOriginZ or not tileWidth or not tileDepth or
            math.abs((tonumber(tile.origin_x_studs) or math.huge) - tileOriginX) > 0.01 or
            math.abs((tonumber(tile.origin_z_studs) or math.huge) - tileOriginZ) > 0.01 or
            math.abs((tonumber(tile.width_studs) or math.huge) - tileWidth) > 0.01 or
            math.abs((tonumber(tile.depth_studs) or math.huge) - tileDepth) > 0.01 then
            error("Instances.json tile bounds do not match Height.json")
        end
        if type(tile.name) ~= "string" or tile.name == "" or not tile.name:match("^[%w_%-]+$") then
            error("Instances.json has an invalid tile name")
        end
        local knownAssets = {}
        for _, assetKey in ipairs(environment.asset_library.asset_keys) do
            if type(assetKey) ~= "string" or not assetKey:match("^[%w_%-]+$") then
                error("Instances.json contains an invalid asset key")
            end
            knownAssets[assetKey] = true
        end
        local seenIds = {}
        local minX, maxX = tileOriginX - tileWidth * 0.5, tileOriginX + tileWidth * 0.5
        local minZ, maxZ = tileOriginZ - tileDepth * 0.5, tileOriginZ + tileDepth * 0.5
        for index, placement in ipairs(environment.instances) do
            if type(placement) ~= "table" or
                type(placement.id) ~= "string" or placement.id == "" or seenIds[placement.id] or
                type(placement.asset_key) ~= "string" or not knownAssets[placement.asset_key] or
                (placement.category ~= "tree" and placement.category ~= "rock" and
                    placement.category ~= "vegetation" and placement.category ~= "riverbank" and
                    placement.category ~= "debris" and placement.category ~= "ice") or
                type(placement.position) ~= "table" or #placement.position ~= 3 or
                type(placement.normal) ~= "table" or #placement.normal ~= 3 then
                error("Instances.json contains an invalid placement at index " .. tostring(index))
            end
            seenIds[placement.id] = true
            for axis = 1, 3 do
                local coordinate = placement.position[axis]
                local normalValue = placement.normal[axis]
                if type(coordinate) ~= "number" or coordinate ~= coordinate or
                    coordinate == math.huge or coordinate == -math.huge or
                    type(normalValue) ~= "number" or normalValue ~= normalValue or
                    normalValue == math.huge or normalValue == -math.huge then
                    error("Instances.json contains a non-finite transform at placement " .. tostring(index))
                end
            end
            if placement.position[1] < minX - 1 or placement.position[1] > maxX + 1 or
                placement.position[3] < minZ - 1 or placement.position[3] > maxZ + 1 then
                error("Instances.json contains a placement outside the tile bounds")
            end
            if placement.position[2] < minHeight - 0.1 or placement.position[2] > maxHeight + 0.1 then
                error("Instances.json contains a placement outside the imported elevation range")
            end
            local nx, ny, nz = placement.normal[1], placement.normal[2], placement.normal[3]
            local normalLength = math.sqrt(nx * nx + ny * ny + nz * nz)
            if normalLength < 0.95 or normalLength > 1.05 or ny <= 0 then
                error("Instances.json contains an invalid surface normal")
            end
            if type(placement.yaw_radians) ~= "number" or
                placement.yaw_radians ~= placement.yaw_radians or
                placement.yaw_radians == math.huge or placement.yaw_radians == -math.huge or
                type(placement.scale) ~= "number" or placement.scale ~= placement.scale or
                placement.scale == math.huge or placement.scale == -math.huge or
                placement.scale < 0.25 or placement.scale > 2.5 then
                error("Instances.json contains an invalid scale or yaw")
            end
            if environmentVersion == 2 then
                local radius = tonumber(placement.collision_radius_studs)
                local ecology = placement.ecology
                if not radius or radius ~= radius or radius == math.huge or radius == -math.huge or
                    radius <= 0 or radius > 64 or type(ecology) ~= "table" then
                    error("Instances.json v2 placement is missing valid collision or ecology metadata")
                end
                for _, field in ipairs({"age_years", "growth", "health", "biomass", "shade"}) do
                    local value = tonumber(ecology[field])
                    if not value or value ~= value or value == math.huge or value == -math.huge then
                        error("Instances.json contains invalid ecology metadata at placement " .. tostring(index))
                    end
                end
                if ecology.age_years < 0 or ecology.age_years > 300 or ecology.age_years % 1 ~= 0 or
                    ecology.growth < 0 or ecology.growth > 1 or ecology.health < 0 or ecology.health > 1 or
                    ecology.biomass < 0 or ecology.biomass > 1 or ecology.shade < 0 or ecology.shade > 1 then
                    error("Instances.json contains out-of-range ecology metadata at placement " .. tostring(index))
                end
                for field, bounds in pairs({
                    soil_nutrient = {0, 1},
                    water_availability = {0, 1},
                    drought_stress = {0, 1},
                    canopy_cover = {0, 1},
                    decay = {0, 1},
                }) do
                    if ecology[field] ~= nil then
                        local value = tonumber(ecology[field])
                        if not meshIsFinite(value) or value < bounds[1] or value > bounds[2] then
                            error("Instances.json contains invalid " .. field .. " metadata at placement " .. tostring(index))
                        end
                    end
                end
                for _, field in ipairs({"fire_event", "seedling"}) do
                    if ecology[field] ~= nil and type(ecology[field]) ~= "boolean" then
                        error("Instances.json contains invalid " .. field .. " metadata at placement " .. tostring(index))
                    end
                end
                local context = placement.environmental_context
                if context ~= nil then
                    if type(context) ~= "table" then
                        error("Instances.json contains invalid environmental_context at placement " .. tostring(index))
                    end
                    for field, bounds in pairs({
                        moisture = {0, 1},
                        water_proximity = {0, 1},
                        snow_cover = {0, 1},
                        glacier_ice = {0, 1},
                        vegetation_coverage = {0, 1},
                        biome_transition = {0, 1},
                    }) do
                        if context[field] ~= nil then
                            local value = tonumber(context[field])
                            if not meshIsFinite(value) or value < bounds[1] or value > bounds[2] then
                                error("Instances.json contains invalid environmental context " .. field .. " at placement " .. tostring(index))
                            end
                        end
                    end
                    if context.geology_id ~= nil then
                        local geologyId = tonumber(context.geology_id)
                        if not meshIsFinite(geologyId) or geologyId < 0 or geologyId > 65535 or geologyId % 1 ~= 0 then
                            error("Instances.json contains an invalid geology ID at placement " .. tostring(index))
                        end
                    end
                    if context.biome_blend ~= nil then
                        if type(context.biome_blend) ~= "table" or #context.biome_blend > 9 then
                            error("Instances.json contains an invalid biome blend at placement " .. tostring(index))
                        end
                        local weightTotal = 0
                        for _, blend in ipairs(context.biome_blend) do
                            if type(blend) ~= "table" then
                                error("Instances.json contains an invalid biome blend entry at placement " .. tostring(index))
                            end
                            local biomeId = tonumber(blend.biome_id)
                            local weight = tonumber(blend.weight)
                            if not meshIsFinite(biomeId) or biomeId < 1 or biomeId > 255 or biomeId % 1 ~= 0 or
                                not meshIsFinite(weight) or weight < 0 or weight > 1 then
                                error("Instances.json contains an invalid biome blend entry at placement " .. tostring(index))
                            end
                            weightTotal += weight
                        end
                        if #context.biome_blend > 0 and math.abs(weightTotal - 1.0) > 0.02 then
                            error("Instances.json biome blend weights do not sum to one at placement " .. tostring(index))
                        end
                    end
                end
            end
        end
    end
    return {
        heightBytes = heightBytes,
        colorBytes = colorBytes,
        biomeBytes = biomeBytes,
        geology = geology,
        metadata = metadata,
        environment = environment,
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

local function isFiniteNumber(value)
    return type(value) == "number" and value == value and value ~= math.huge and value ~= -math.huge
end

local function readBiomeId(data, pixelX, pixelZ)
    if not data.biomeBytes then
        return nil
    end
    local imageRow = data.depth - pixelZ
    return string.byte(data.biomeBytes, imageRow * data.width + pixelX)
end

local function materialForDepth(data, pixelX, pixelZ, depth, surfaceEntry)
    if not data.geology or not data.biomeBytes or depth <= 4.0 then
        return surfaceEntry
    end
    local biomeId = readBiomeId(data, pixelX, pixelZ)
    local biomeName = biomeId and data.geology.biome_id_map[tostring(biomeId)]
    local profile = biomeName and data.geology.strata_profiles[biomeName]
    if type(profile) ~= "table" then
        return surfaceEntry
    end
    for _, layer in ipairs(profile) do
        local maximumDepth = tonumber(layer.max_depth_studs)
        if isFiniteNumber(maximumDepth) and depth <= maximumDepth then
            local materialName = layer.material
            if materialName == nil then
                return surfaceEntry
            end
            local entry = data.byName[materialName]
            if not entry then
                error("Geology strata references a material missing from palette.json: " .. tostring(materialName))
            end
            return entry
        end
    end
    return surfaceEntry
end

local function bucketKey(bucketX, bucketZ)
    return tostring(bucketX) .. ":" .. tostring(bucketZ)
end

local function addSpatialFeature(buckets, kind, feature, worldMinX, worldMinZ, width, depth)
    if feature._maxX < worldMinX or feature._minX > worldMinX + width * 4 or
        feature._maxZ < worldMinZ or feature._minZ > worldMinZ + depth * 4 then
        return
    end
    local minX = math.clamp(math.floor((feature._minX - worldMinX) / 4), 0, width - 1)
    local maxX = math.clamp(math.floor((feature._maxX - worldMinX) / 4), 0, width - 1)
    local minZ = math.clamp(math.floor((feature._minZ - worldMinZ) / 4), 0, depth - 1)
    local maxZ = math.clamp(math.floor((feature._maxZ - worldMinZ) / 4), 0, depth - 1)
    if maxX < minX or maxZ < minZ then
        return
    end
    for bx = math.floor(minX / 128), math.floor(maxX / 128) do
        for bz = math.floor(minZ / 128), math.floor(maxZ / 128) do
            local key = bucketKey(bx, bz)
            local bucket = buckets[key]
            if not bucket then
                bucket = { caves = {}, chambers = {}, overhangs = {} }
                buckets[key] = bucket
            end
            table.insert(bucket[kind], feature)
        end
    end
end

local function buildGeologyBuckets(data, worldMinX, worldMinZ)
    local buckets = {}
    local geology = data.geology
    if not geology then
        return buckets
    end
    for _, segment in ipairs(geology.cave_segments) do
        local a, b = segment.start, segment["end"]
        local radius = tonumber(segment.radius)
        if type(a) ~= "table" or type(b) ~= "table" or
            #a ~= 3 or #b ~= 3 or not isFiniteNumber(radius) or radius <= 0 then
            error("Geology contains an invalid cave segment")
        end
        for i = 1, 3 do
            if not isFiniteNumber(a[i]) or not isFiniteNumber(b[i]) then
                error("Geology cave coordinates must be finite")
            end
        end
        segment._minX = math.min(a[1], b[1]) - radius
        segment._maxX = math.max(a[1], b[1]) + radius
        segment._minZ = math.min(a[3], b[3]) - radius
        segment._maxZ = math.max(a[3], b[3]) + radius
        addSpatialFeature(buckets, "caves", segment, worldMinX, worldMinZ, data.width, data.depth)
    end
    for _, chamber in ipairs(geology.cave_chambers) do
        local center = chamber.center
        local radius = tonumber(chamber.radius)
        if type(center) ~= "table" or #center ~= 3 or not isFiniteNumber(radius) or radius <= 0 then
            error("Geology contains an invalid cave chamber")
        end
        for i = 1, 3 do
            if not isFiniteNumber(center[i]) then
                error("Geology chamber coordinates must be finite")
            end
        end
        chamber._minX = center[1] - radius
        chamber._maxX = center[1] + radius
        chamber._minZ = center[3] - radius
        chamber._maxZ = center[3] + radius
        addSpatialFeature(buckets, "chambers", chamber, worldMinX, worldMinZ, data.width, data.depth)
    end
    for _, shelf in ipairs(geology.overhangs) do
        local origin, direction = shelf.origin, shelf.direction
        local length = tonumber(shelf.length)
        local halfWidth = tonumber(shelf.half_width)
        local thickness = tonumber(shelf.thickness)
        if type(origin) ~= "table" or #origin ~= 3 or type(direction) ~= "table" or #direction ~= 2 or
            not isFiniteNumber(length) or length <= 0 or
            not isFiniteNumber(halfWidth) or halfWidth <= 0 or
            not isFiniteNumber(thickness) or thickness <= 0 then
            error("Geology contains an invalid overhang descriptor")
        end
        local directionLength = math.sqrt(direction[1] * direction[1] + direction[2] * direction[2])
        if directionLength < 0.99 or directionLength > 1.01 then
            error("Geology overhang direction must be normalized")
        end
        shelf._minX = origin[1] - math.abs(direction[1]) * length - math.abs(direction[2]) * halfWidth
        shelf._maxX = origin[1] + math.abs(direction[1]) * length + math.abs(direction[2]) * halfWidth
        shelf._minZ = origin[3] - math.abs(direction[2]) * length - math.abs(direction[1]) * halfWidth
        shelf._maxZ = origin[3] + math.abs(direction[2]) * length + math.abs(direction[1]) * halfWidth
        addSpatialFeature(buckets, "overhangs", shelf, worldMinX, worldMinZ, data.width, data.depth)
    end
    return buckets
end

local function pointSegmentDistanceSquared(px, py, pz, startPoint, endPoint)
    local ax, ay, az = startPoint[1], startPoint[2], startPoint[3]
    local bx, by, bz = endPoint[1], endPoint[2], endPoint[3]
    local dx, dy, dz = bx - ax, by - ay, bz - az
    local lengthSquared = dx * dx + dy * dy + dz * dz
    local t = 0
    if lengthSquared > 1e-9 then
        t = math.clamp(((px - ax) * dx + (py - ay) * dy + (pz - az) * dz) / lengthSquared, 0, 1)
    end
    local nx, ny, nz = ax + dx * t, ay + dy * t, az + dz * t
    local ox, oy, oz = px - nx, py - ny, pz - nz
    return ox * ox + oy * oy + oz * oz
end

local function isInsideCave(bucket, worldX, worldY, worldZ)
    if not bucket then
        return false
    end
    for _, segment in ipairs(bucket.caves) do
        local radius = tonumber(segment.radius)
        if pointSegmentDistanceSquared(worldX, worldY, worldZ, segment.start, segment["end"]) <= radius * radius then
            return true
        end
    end
    for _, chamber in ipairs(bucket.chambers) do
        local center = chamber.center
        local dx, dy, dz = worldX - center[1], worldY - center[2], worldZ - center[3]
        local radius = tonumber(chamber.radius)
        if dx * dx + dy * dy + dz * dz <= radius * radius then
            return true
        end
    end
    return false
end

local function overhangOccupancy(bucket, worldX, worldZ, cellBottom, cellTop, surfaceY, scale)
    if not bucket or scale <= 0 then
        return 0
    end
    local best = 0
    for _, shelf in ipairs(bucket.overhangs) do
        local origin, direction = shelf.origin, shelf.direction
        local dx, dz = worldX - origin[1], worldZ - origin[3]
        local along = dx * direction[1] + dz * direction[2]
        local across = -dx * direction[2] + dz * direction[1]
        local length = shelf.length * scale
        local halfWidth = shelf.half_width * scale
        local top = origin[2]
        local bottom = top - shelf.thickness * scale
        if along >= 0 and along <= length and math.abs(across) <= halfWidth and surfaceY < top - 4 then
            local overlap = math.max(0, math.min(cellTop, top) - math.max(cellBottom, bottom))
            best = math.max(best, math.clamp(overlap / 4, 0, 1))
        end
    end
    return best
end

local function validateVoxelReadback(data, minHeight, maxHeight, minX, minZ, yMin, yCells,
                                   fallbackEntry, rockEntry, seaLevel, caveStrength,
                                   useMaterialSlots, materialSlots, geologyBuckets, overhangStrength)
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
        local surface = {
            height = minHeight + (readHeight(data, pixelX, pixelZ) / 65535) * (maxHeight - minHeight),
            material = readSurfaceMaterial(data, pixelX, pixelZ),
        }
        local voxelY = math.clamp(
            math.ceil((surface.height - yMin) / 4 - 1e-9) - 1,
            0,
            yCells - 1
        )
        local cellBottom = yMin + voxelY * 4
        local expectedOccupancy = math.clamp((surface.height - cellBottom) / 4, 0, 1)
        local x0 = minX + (pixelX - 1) * 4
        local z0 = minZ + (pixelZ - 1) * 4
        local pixelWorldX = minX + (pixelX - 0.5) * 4
        local pixelWorldZ = minZ + (pixelZ - 0.5) * 4
        local bucket = geologyBuckets[bucketKey(math.floor((pixelX - 1) / 128), math.floor((pixelZ - 1) / 128))]
        local shelfFill = overhangOccupancy(
            bucket, pixelWorldX, pixelWorldZ, cellBottom, cellBottom + 4, surface.height, overhangStrength
        )
        local shelfApplied = shelfFill > expectedOccupancy
        if shelfApplied then
            expectedOccupancy = shelfFill
        end
        if data.geology and isInsideCave(bucket, pixelWorldX, cellBottom + 2, pixelWorldZ) then
            expectedOccupancy = 0
        elseif not data.geology and caveStrength > 0 and expectedOccupancy > 0 and
            surface.height - cellBottom > 24 then
            local caveField = math.abs(math.noise(pixelWorldX * 0.0018, (cellBottom + 2) * 0.0018, pixelWorldZ * 0.0018))
            local caveGate = math.noise(pixelWorldX * 0.00055 + 14, (cellBottom + 2) * 0.00055, pixelWorldZ * 0.00055 - 8)
            if caveField < caveStrength * 0.35 and caveGate > -0.05 then
                expectedOccupancy = 0
            end
        end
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
            local chosen = shelfApplied and rockEntry or surface.material
            if chosen.name == "Water" then
                chosen = data.byName.Mud or data.byName.Sand or fallbackEntry
            elseif chosen.name == "Air" then
                chosen = fallbackEntry
            end
            if not shelfApplied then
                if data.geology then
                    chosen = materialForDepth(data, pixelX, pixelZ, surface.height - (cellBottom + 2), chosen)
                elseif surface.height - cellBottom > 8 then
                    chosen = rockEntry
                end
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


local function nativeTerrainBounds(data, foundationDepth)
    local meta = data.metadata
    local widthStuds = tonumber(meta.width_studs)
    local depthStuds = tonumber(meta.depth_studs)
    local originX = tonumber(meta.tile_origin_x_studs)
    local originZ = tonumber(meta.tile_origin_z_studs)
    local minHeight = tonumber(meta.heightmap_minimum_y_studs)
    local maxHeight = tonumber(meta.heightmap_maximum_y_studs)
    if not widthStuds or not depthStuds or not originX or not originZ or
        not minHeight or not maxHeight or not meshIsFinite(foundationDepth) then
        error("Height.json is missing valid native Terrain target bounds")
    end
    local minX = originX - widthStuds * 0.5
    local maxX = originX + widthStuds * 0.5
    local minZ = originZ - depthStuds * 0.5
    local maxZ = originZ + depthStuds * 0.5
    local minY = math.floor((minHeight - foundationDepth) / 4) * 4
    local maxY = math.ceil(maxHeight / 4) * 4
    for _, coordinate in ipairs({minX, maxX, minZ, maxZ, minY, maxY}) do
        if math.abs(coordinate / 4 - math.round(coordinate / 4)) > 0.001 then
            error("Native Terrain target bounds must align to the 4-stud voxel grid")
        end
    end
    local yCells = math.floor((maxY - minY) / 4 + 0.5)
    if yCells < 1 then
        error("Native Terrain target has an invalid vertical voxel range")
    end
    return {
        minX = minX, maxX = maxX, minY = minY, maxY = maxY,
        minZ = minZ, maxZ = maxZ,
        yCells = yCells,
    }
end

local function nativeTerrainRegistry()
    local registry = workspace:FindFirstChild("RBLX_Terrain_ImportRegistry")
    if registry and (
        not registry:IsA("Folder")
        or registry:GetAttribute("RBLXTerrainGenerated") ~= true
    ) then
        error("Workspace.RBLX_Terrain_ImportRegistry is not owned by this importer; rename it before importing.")
    end
    return registry
end

local function validateNativeTerrainTarget(data, foundationDepth)
    local bounds = nativeTerrainBounds(data, foundationDepth)
    local tileName = data.tileName
    if type(tileName) ~= "string" or tileName == "" then
        tileName = string.format(
            "ManualTile_%d_%d",
            math.round(bounds.minX),
            math.round(bounds.minZ)
        )
        data.tileName = tileName
    end
    local registry = nativeTerrainRegistry()
    local existing = registry and registry:FindFirstChild(tileName)
    local function matchesRecord(record)
        if not record or not record:IsA("Folder") or
            record:GetAttribute("RBLXTerrainGenerated") ~= true then
            return false
        end
        for key, value in pairs({
            RBLXTerrainMinX = bounds.minX, RBLXTerrainMaxX = bounds.maxX,
            RBLXTerrainMinY = bounds.minY, RBLXTerrainMaxY = bounds.maxY,
            RBLXTerrainMinZ = bounds.minZ, RBLXTerrainMaxZ = bounds.maxZ,
        }) do
            local recorded = record:GetAttribute(key)
            if type(recorded) ~= "number" or math.abs(recorded - value) > 0.01 then
                return false
            end
        end
        return true
    end
    if existing then
        if not matchesRecord(existing) then
            error("The generated Terrain tile registry entry has different bounds or is invalid: " .. tileName)
        end
        return bounds
    end
    if registry then
        for _, record in ipairs(registry:GetChildren()) do
            if record:IsA("Folder") and record:GetAttribute("RBLXTerrainGenerated") == true then
                local minX = record:GetAttribute("RBLXTerrainMinX")
                local maxX = record:GetAttribute("RBLXTerrainMaxX")
                local minY = record:GetAttribute("RBLXTerrainMinY")
                local maxY = record:GetAttribute("RBLXTerrainMaxY")
                local minZ = record:GetAttribute("RBLXTerrainMinZ")
                local maxZ = record:GetAttribute("RBLXTerrainMaxZ")
                if type(minX) == "number" and type(maxX) == "number" and
                    type(minY) == "number" and type(maxY) == "number" and
                    type(minZ) == "number" and type(maxZ) == "number" and
                    bounds.minX < maxX - 0.01 and bounds.maxX > minX + 0.01 and
                    bounds.minY < maxY - 0.01 and bounds.maxY > minY + 0.01 and
                    bounds.minZ < maxZ - 0.01 and bounds.maxZ > minZ + 0.01 then
                    error("The target Terrain region overlaps another generated tile (" ..
                        record.Name .. "); re-export the same tile grid or remove the old import with Undo.")
                end
            end
        end
    end

    -- First-time imports may only write into empty native Terrain. Read the
    -- target in bounded regions so unrelated existing Terrain is never erased.
    -- Large targets require an explicit operator opt-in after checking the
    -- destination is empty; exact registered replacements skip this scan.
    local widthCells = data.width
    local depthCells = data.depth
    local tileVoxelCount = widthCells * depthCells * bounds.yCells
    if tileVoxelCount > MAX_TERRAIN_PREFLIGHT_VOXELS then
        if workspace:GetAttribute("RBLXTerrainAllowUnregisteredTerrainWrite") == true then
            setStatus("Large unregistered Terrain region accepted under the explicit Workspace opt-in.")
            return bounds
        end
        error(
            "The first-import empty-Terrain scan exceeds the 4,194,304 voxel safety budget. " ..
            "After verifying that the entire target is empty, set Workspace attribute " ..
            "RBLXTerrainAllowUnregisteredTerrainWrite=true and retry. Exact registered replacements do not need this opt-in."
        )
    end
    local maxXY = 128
    local chunkY = math.max(1, math.floor(MAX_TERRAIN_VOXELS_PER_WRITE / (maxXY * maxXY)))
    for xStart = 0, widthCells - 1, maxXY do
        local sizeX = math.min(maxXY, widthCells - xStart)
        for zStart = 0, depthCells - 1, maxXY do
            local sizeZ = math.min(maxXY, depthCells - zStart)
            for yStart = 0, bounds.yCells - 1, chunkY do
                if cancelRequested then
                    importCancelled = true
                    error("Terrain preflight cancelled before any write")
                end
                local sizeY = math.min(chunkY, bounds.yCells - yStart)
                local voxelCount = sizeX * sizeY * sizeZ
                if voxelCount > MAX_TERRAIN_VOXELS_PER_CALL then
                    error("Terrain preflight block exceeds the 4,194,304 voxel API limit")
                end
                local x0 = bounds.minX + xStart * 4
                local y0 = bounds.minY + yStart * 4
                local z0 = bounds.minZ + zStart * 4
                for _, coordinate in ipairs({x0, y0, z0}) do
                    if math.abs(coordinate / 4 - math.round(coordinate / 4)) > 0.001 then
                        error("Terrain read region is not aligned to the 4-stud voxel grid")
                    end
                end
                local region = Region3.new(
                    Vector3.new(x0, y0, z0),
                    Vector3.new(x0 + sizeX * 4, y0 + sizeY * 4, z0 + sizeZ * 4)
                )
                local ok, materials, occupancy = pcall(function()
                    return Terrain:ReadVoxels(region, 4)
                end)
                if not ok then
                    error("Terrain:ReadVoxels preflight failed: " .. tostring(materials))
                end
                for localX = 1, sizeX do
                    for localY = 1, sizeY do
                        for localZ = 1, sizeZ do
                            if occupancy[localX][localY][localZ] > 0.001 or
                                materials[localX][localY][localZ] ~= Enum.Material.Air then
                                error(
                                    "The target includes existing unregistered Terrain at " ..
                                    string.format("(%d, %d, %d)", x0 + (localX - 1) * 4, y0 + (localY - 1) * 4, z0 + (localZ - 1) * 4) ..
                                    ". Import only into an empty region or Undo the previous generated tile first."
                                )
                            end
                        end
                    end
                end
                setStatus(string.format(
                    "Checking target Terrain for tile %s: X %d-%d, Z %d-%d",
                    tileName, xStart + 1, xStart + sizeX, zStart + 1, zStart + sizeZ
                ))
                task.wait()
            end
        end
    end
    return bounds
end

local function markNativeTerrainTile(data, foundationDepth)
    local bounds = nativeTerrainBounds(data, foundationDepth)
    local registry = nativeTerrainRegistry()
    if not registry then
        registry = Instance.new("Folder")
        registry.Name = "RBLX_Terrain_ImportRegistry"
        registry:SetAttribute("RBLXTerrainGenerated", true)
        registry.Parent = workspace
    end
    local record = registry:FindFirstChild(data.tileName)
    if not record then
        record = Instance.new("Folder")
        record.Name = data.tileName
        record.Parent = registry
    end
    record:SetAttribute("RBLXTerrainGenerated", true)
    record:SetAttribute("RBLXTerrainResolution", 4)
    record:SetAttribute("RBLXTerrainPackageId", tostring(data.packageId or "manual"))
    record:SetAttribute("RBLXTerrainMinX", bounds.minX)
    record:SetAttribute("RBLXTerrainMaxX", bounds.maxX)
    record:SetAttribute("RBLXTerrainMinY", bounds.minY)
    record:SetAttribute("RBLXTerrainMaxY", bounds.maxY)
    record:SetAttribute("RBLXTerrainMinZ", bounds.minZ)
    record:SetAttribute("RBLXTerrainMaxZ", bounds.maxZ)
end

local getCustomEnvironmentLodGroups

local function validateEnvironmentDependencies(data)
    local manifest = data.environment
    if not manifest or #manifest.instances == 0 then
        return
    end
    local assetFolder = ServerStorage:FindFirstChild("RBLXTerrainAssets")
    if not assetFolder or not assetFolder:IsA("Folder") then
        error("Missing ServerStorage/RBLXTerrainAssets; add authored Models/BaseParts for this export before importing.")
    end
    local hasCustomEnvironmentLod = false
    for _, assetKey in ipairs(manifest.asset_library.asset_keys) do
        local template = assetFolder:FindFirstChild(assetKey)
        if not template then
            error("Missing environment dependency ServerStorage/RBLXTerrainAssets/" .. assetKey)
        end
        if (not template:IsA("Model") and not template:IsA("BasePart")) or not template.Archivable then
            error("Environment dependency " .. assetKey .. " must be an Archivable Model or BasePart")
        end
        hasCustomEnvironmentLod = hasCustomEnvironmentLod or getCustomEnvironmentLodGroups(template)
    end
    local generation = manifest.generation or {}
    local lodSettings = generation.lod or {}
    if lodSettings.enabled and hasCustomEnvironmentLod and
        not StarterPlayer:FindFirstChild("StarterPlayerScripts") then
        error("StarterPlayerScripts is unavailable for the environment LOD controller.")
    end
    local environmentRoot = workspace:FindFirstChild("RBLX_Environment")
    if environmentRoot and not environmentRoot:IsA("Folder") then
        error("Workspace.RBLX_Environment exists but is not a Folder")
    end
    local tileFolder = environmentRoot and environmentRoot:FindFirstChild(manifest.tile.name)
    if tileFolder and (
        not tileFolder:IsA("Folder") or
        tileFolder:GetAttribute("RBLXTerrainGenerated") ~= true
    ) then
        error("Workspace.RBLX_Environment/" .. manifest.tile.name ..
            " already exists but is not a generated environment folder")
    end
end

local function validateMeshPackageDestination(data)
    local manifest = data.manifest
    if manifest.lod.enabled and not StarterPlayer:FindFirstChild("StarterPlayerScripts") then
        error("StarterPlayerScripts is not available; create the standard container before importing mesh packages.")
    end
    local collisionText = string.lower(string.gsub(meshCollisionInput.Text, "%s+", ""))
    if collisionText ~= "true" and collisionText ~= "false" then
        error("Collision proxy setting must be true or false.")
    end
    local batchSize = tonumber(meshBatchInput.Text)
    if not batchSize or batchSize % 1 ~= 0 or batchSize < 1 or batchSize > 8 then
        error("Mesh chunk batch size must be an integer from 1 to 8.")
    end
    local fidelity = string.upper(string.gsub(meshCollisionFidelityInput.Text, "[^%w]", ""))
    if not ({
        BOX = true, HULL = true, DEFAULT = true,
        PRECISECONVEXDECOMPOSITION = true,
    })[fidelity] then
        error("Collision fidelity must be Box, Hull, Default or PreciseConvexDecomposition.")
    end
    if manifest.format_version == 1 then
        local tier = tonumber(meshLodInput.Text)
        if not tier or tier % 1 ~= 0 or tier < 0 or tier > 2 then
            error("Legacy mesh LOD tier must be 0, 1 or 2.")
        end
    end
    local rootFolder = workspace:FindFirstChild("RBLX_TerrainMeshes")
    if rootFolder and not rootFolder:IsA("Folder") then
        error("Workspace.RBLX_TerrainMeshes exists but is not a Folder.")
    end
    local packageFolder = rootFolder and rootFolder:FindFirstChild(data.package_name)
    if packageFolder and (
        not packageFolder:IsA("Folder") or
        packageFolder:GetAttribute("RBLXTerrainGenerated") ~= true
    ) then
        error("Workspace.RBLX_TerrainMeshes/" .. data.package_name ..
            " already exists and is not a generated folder")
    end
end

local function buildVoxelTile(data, caveStrength, foundationDepth, overhangStrength)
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

    -- Scan material names without retaining a table for every tile column.
    -- Surface values are decoded only for the current bounded write block.
    local usedNames = {}
    for pixelX = 1, data.width do
        for pixelZ = 1, data.depth do
            local surfaceEntry = readSurfaceMaterial(data, pixelX, pixelZ)
            usedNames[surfaceEntry.name] = true
        end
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
    if data.geology then
        for biomeName, profile in pairs(data.geology.strata_profiles) do
            if type(profile) ~= "table" then
                error("Geology strata profile is invalid for biome " .. tostring(biomeName))
            end
            for _, layer in ipairs(profile) do
                local materialName = layer.material
                if materialName ~= nil then
                    if type(materialName) ~= "string" or not data.byName[materialName] then
                        error("Geology strata references an unknown palette material: " .. tostring(materialName))
                    end
                    usedNames[materialName] = true
                end
            end
        end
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
    local maxVoxelsPerWrite = MAX_TERRAIN_VOXELS_PER_WRITE
    local chunkY = math.max(1, math.floor(maxVoxelsPerWrite / (maxChunkXY * maxChunkXY)))
    local geologyBuckets = buildGeologyBuckets(data, minX, minZ)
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
            local chunkColumns = table.create(sizeX)
            for localX = 1, sizeX do
                local pixelX = xStart + localX - 1
                local column = table.create(sizeZ)
                for localZ = 1, sizeZ do
                    local pixelZ = zStart + localZ - 1
                    local q = readHeight(data, pixelX, pixelZ)
                    local surfaceY = minHeight + (q / 65535) * (maxHeight - minHeight)
                    column[localZ] = { height = surfaceY, material = readSurfaceMaterial(data, pixelX, pixelZ) }
                end
                chunkColumns[localX] = column
            end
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
                    local pixelWorldX = minX + (pixelX - 0.5) * 4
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
                            local pixelWorldZ = minZ + (pixelZ - 0.5) * 4
                            local column = chunkColumns[localX][localZ]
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
                            local depthBelowSurface = surfaceY - (cellBottom + 2)
                            if data.geology and depthBelowSurface > 4 then
                                chosenEntry = materialForDepth(data, pixelX, pixelZ, depthBelowSurface, chosenEntry)
                            end
                            if solidOccupancy > 0 and (surfaceY - cellBottom) > 8 and not data.geology then
                                materialName = rockEntry.name
                                materialValue = rockMaterial
                            elseif chosenEntry and chosenEntry.name ~= "Water" and chosenEntry.name ~= "Air" then
                                materialName = chosenEntry.name
                                materialValue = materialEnums[materialName] or fallbackMaterial
                            elseif solidOccupancy > 0 then
                                materialName = fallbackEntry.name
                                materialValue = fallbackMaterial
                            end

                            local worldY = cellBottom + 2
                            local bucketX = math.floor((pixelX - 1) / maxChunkXY)
                            local bucketZ = math.floor((pixelZ - 1) / maxChunkXY)
                            local geologyBucket = geologyBuckets[bucketKey(bucketX, bucketZ)]
                            local shelfFill = overhangOccupancy(
                                geologyBucket, pixelWorldX, pixelWorldZ,
                                cellBottom, cellBottom + 4, surfaceY, overhangStrength
                            )
                            if shelfFill > solidOccupancy then
                                solidOccupancy = shelfFill
                                materialName = rockEntry.name
                                materialValue = rockMaterial
                            end
                            if data.geology and isInsideCave(geologyBucket, pixelWorldX, worldY, pixelWorldZ) then
                                solidOccupancy = 0
                            elseif not data.geology and caveStrength > 0 and solidOccupancy > 0 and
                                surfaceY - cellBottom > 24 then
                                local caveField = math.abs(math.noise(
                                    pixelWorldX * 0.0018,
                                    worldY * 0.0018,
                                    pixelWorldZ * 0.0018
                                ))
                                local caveGate = math.noise(
                                    pixelWorldX * 0.00055 + 14,
                                    worldY * 0.00055,
                                    pixelWorldZ * 0.00055 - 8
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
                local voxelCount = sizeX * sizeY * sizeZ
                if voxelCount > MAX_TERRAIN_VOXELS_PER_CALL then
                    error("Terrain:WriteVoxelChannels block exceeds the 4,194,304 voxel API limit")
                end
                for _, coordinate in ipairs({x0, y0, z0}) do
                    if math.abs(coordinate / 4 - math.round(coordinate / 4)) > 0.001 then
                        error("Terrain write region is not aligned to the 4-stud voxel grid")
                    end
                end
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
                importWriteCount += 1
                setStatus(string.format("Writing voxel Terrain: %d/%d chunks (%.1f%%)", completedWrites, totalWrites, completedWrites / totalWrites * 100))
                task.wait()
            end
        end
    end

    local verified, sampleCount = validateVoxelReadback(
        data, minHeight, maxHeight, minX, minZ, yMin, yCells,
        fallbackEntry, rockEntry, seaLevel, caveStrength, useMaterialSlots, materialSlots,
        geologyBuckets, overhangStrength
    )
    local elapsed = os.clock() - startClock
    setStatus(string.format(
        "Finished voxel import: %d × %d columns, %d vertical cells, %d writes in %.1fs. Read-back verified %d/%d unique samples.",
        data.width, data.depth, yCells, completedWrites, elapsed, verified, sampleCount
    ))
end


local function environmentPlacementCFrame(placement)
    local position = placement.position
    local normal = placement.normal
    local up = Vector3.new(normal[1], normal[2], normal[3]).Unit
    local yaw = placement.yaw_radians
    local forward = Vector3.new(math.sin(yaw), 0, math.cos(yaw))
    forward = forward - up * forward:Dot(up)
    if forward.Magnitude < 1e-4 then
        forward = Vector3.new(0, 0, 1) - up * up.Z
    end
    forward = forward.Unit
    local right = forward:Cross(up).Unit
    return CFrame.fromMatrix(
        Vector3.new(position[1], position[2], position[3]),
        right,
        up,
        -forward
    )
end

local function stripRuntimeScripts(instance)
    for _, descendant in ipairs(instance:GetDescendants()) do
        if descendant:IsA("Script") or descendant:IsA("LocalScript") or descendant:IsA("ModuleScript") then
            descendant:Destroy()
        end
    end
end

local function anchorEnvironmentParts(instance)
    if instance:IsA("BasePart") then
        instance.Anchored = true
    end
    for _, descendant in ipairs(instance:GetDescendants()) do
        if descendant:IsA("BasePart") then
            descendant.Anchored = true
        end
    end
end


local CLIENT_ENVIRONMENT_LOD_CONTROLLER_SOURCE = [==[
local AssetService = game:GetService("AssetService")
local CollectionService = game:GetService("CollectionService")
local TAG = "RBLXTerrainEnvironmentLODGroup"
local states = {}

local function forEachPart(group, callback)
    if not group then return end
    if group:IsA("BasePart") then callback(group) end
    for _, descendant in ipairs(group:GetDescendants()) do
        if descendant:IsA("BasePart") then callback(descendant) end
    end
end

local function setGroupPhysics(group, enabled)
    if enabled then return end
    forEachPart(group, function(part)
        part.CanCollide = false
        part.CanTouch = false
        part.CanQuery = false
    end)
end

local function setGroupLocalTransparency(group, transparency)
    forEachPart(group, function(part)
        part.LocalTransparencyModifier = transparency
    end)
end

local function loadedGroup(model)
    local group = model:FindFirstChild("RBLXTerrainLOD0")
    if group then return group, 0 end
    for tier = 1, 2 do
        group = model:FindFirstChild("RBLXTerrainLOD" .. tostring(tier))
        if group then return group, tier end
    end
    return nil, nil
end

local function loadTier(state, tier, requestId)
    local function finish()
        if requestId == state.requestId then
            state.loading = false
        end
    end
    local function fail(message)
        if requestId == state.requestId then
            state.failedTier = tier
            state.retryAfter = os.clock() + 10
            state.loading = false
        end
        warn(message)
    end
    local assetId = state.assetIds[tier]
    if not assetId or assetId <= 0 then
        fail("RBLX Terrain custom LOD has no published asset for tier " .. tostring(tier))
        return
    end
    local ok, assetModel = pcall(function()
        return AssetService:LoadAssetAsync(assetId)
    end)
    if not ok then
        fail("RBLX Terrain could not load environment LOD asset " .. tostring(assetId) ..
            ". The active tier and collision proxy are retained. Check asset ownership, third-party asset permission and sandbox capabilities. " ..
            tostring(assetModel))
        return
    end
    if state.cancelled or requestId ~= state.requestId or not state.model.Parent then
        if assetModel then assetModel:Destroy() end
        finish()
        return
    end
    if not assetModel or not assetModel:IsA("Model") then
        if assetModel then assetModel:Destroy() end
        fail("RBLX Terrain LOD asset " .. tostring(assetId) .. " did not load as a Model")
        return
    end
    local children = assetModel:GetChildren()
    if #children ~= 1 or (not children[1]:IsA("Model") and not children[1]:IsA("BasePart")) then
        assetModel:Destroy()
        fail("RBLX Terrain LOD asset " .. tostring(assetId) .. " must contain exactly one Model or BasePart")
        return
    end
    local nextGroup = children[1]
    local transformOk, transformError = pcall(function()
        assetModel:ScaleTo(state.model:GetScale())
        assetModel:PivotTo(state.model:GetPivot())
    end)
    if not transformOk then
        assetModel:Destroy()
        fail("RBLX Terrain could not position environment LOD tier " .. tostring(tier) .. ": " .. tostring(transformError))
        return
    end
    nextGroup.Name = "RBLXTerrainLOD" .. tostring(tier)
    -- Render LODs are never authoritative colliders. Collision stays in the
    -- dedicated RBLXTerrainCollision group or in the hidden LOD0 fallback.
    setGroupPhysics(nextGroup, false)
    nextGroup.Parent = state.model
    assetModel:Destroy()
    if state.cancelled or requestId ~= state.requestId or not state.model.Parent then
        nextGroup:Destroy()
        finish()
        return
    end

    local oldGroup = state.group
    state.group = nextGroup
    state.tier = tier
    state.failedTier = nil
    state.retryAfter = nil
    setGroupLocalTransparency(state.collisionProxy, 1)
    if oldGroup and oldGroup ~= state.collisionProxy and oldGroup.Parent then
        oldGroup:Destroy()
    end
    if state.initialLod0 ~= state.collisionProxy
        and state.initialLod0 ~= nextGroup
        and state.initialLod0.Parent then
        state.initialLod0:Destroy()
    end
    finish()
end

local function requestTier(state, tier)
    state.desiredTier = tier
    if tier == state.tier then return end

    -- When LOD0 itself is the collision proxy, reuse it instead of loading a
    -- duplicate LOD0 asset. A stale in-flight load is invalidated safely.
    if tier == 0 and state.collisionProxy == state.initialLod0 then
        state.requestId += 1
        state.loading = false
        state.failedTier = nil
        state.retryAfter = nil
        local oldGroup = state.group
        state.group = state.collisionProxy
        state.tier = 0
        setGroupLocalTransparency(state.collisionProxy, 0)
        if oldGroup and oldGroup ~= state.collisionProxy and oldGroup.Parent then
            oldGroup:Destroy()
        end
        return
    end

    if state.failedTier == tier and os.clock() < (state.retryAfter or 0) then
        return
    end
    if state.loading then return end
    state.loading = true
    state.requestId += 1
    local requestId = state.requestId
    task.spawn(function()
        loadTier(state, tier, requestId)
        if state.cancelled then return end
        if not state.loading and state.desiredTier ~= state.tier then
            requestTier(state, state.desiredTier)
        end
    end)
end

local function attach(model)
    if states[model] or not model:IsA("Model") then return end
    local group, tier = loadedGroup(model)
    if not group then return end
    local assetIds = {
        [0] = tonumber(model:GetAttribute("RBLXTerrainEnvironmentLODAsset0")),
        [1] = tonumber(model:GetAttribute("RBLXTerrainEnvironmentLODAsset1")),
        [2] = tonumber(model:GetAttribute("RBLXTerrainEnvironmentLODAsset2")),
    }
    if not assetIds[0] or not assetIds[1] or not assetIds[2] then
        warn(model:GetFullName() .. " is missing a published environment LOD asset ID. Keeping its authored LOD0 group.")
        return
    end
    local offset = model:GetAttribute("RBLXTerrainEnvironmentLODCenterOffset")
    if typeof(offset) ~= "Vector3" then offset = Vector3.zero end
    local dedicatedCollision = model:FindFirstChild("RBLXTerrainCollision")
    local collisionProxy = dedicatedCollision or group
    if dedicatedCollision then
        setGroupPhysics(group, false)
        setGroupLocalTransparency(collisionProxy, 1)
    end
    states[model] = {
        model = model,
        group = group,
        tier = tier,
        desiredTier = tier,
        initialLod0 = group,
        collisionProxy = collisionProxy,
        assetIds = assetIds,
        center = model:GetPivot():PointToWorldSpace(offset),
        radius = math.max(0, tonumber(model:GetAttribute("RBLXTerrainEnvironmentLODBoundsRadius")) or 0),
        medium = tonumber(model:GetAttribute("RBLXTerrainEnvironmentLODMedium")) or 320,
        low = tonumber(model:GetAttribute("RBLXTerrainEnvironmentLODLow")) or 900,
        hysteresis = tonumber(model:GetAttribute("RBLXTerrainEnvironmentLODHysteresis")) or 40,
        loading = false,
        requestId = 0,
        failedTier = nil,
        retryAfter = 0,
        cancelled = false,
    }
end

local function detach(model)
    local state = states[model]
    if not state then return end
    state.cancelled = true
    state.requestId += 1
    states[model] = nil
end

for _, model in ipairs(CollectionService:GetTagged(TAG)) do task.spawn(attach, model) end
CollectionService:GetInstanceAddedSignal(TAG):Connect(function(model) task.spawn(attach, model) end)
CollectionService:GetInstanceRemovedSignal(TAG):Connect(detach)

while true do
    local camera = workspace.CurrentCamera
    if camera then
        local position = camera.CFrame.Position
        for model, state in pairs(states) do
            if not model.Parent then
                detach(model)
            else
                local distance = math.max(0, (position - state.center).Magnitude - state.radius)
                local tier = state.desiredTier
                if tier == 0 then
                    if distance > state.low + state.hysteresis then tier = 2
                    elseif distance > state.medium + state.hysteresis then tier = 1 end
                elseif tier == 1 then
                    if distance < state.medium - state.hysteresis then tier = 0
                    elseif distance > state.low + state.hysteresis then tier = 2 end
                elseif tier == 2 then
                    if distance < state.medium - state.hysteresis then tier = 0
                    elseif distance < state.low - state.hysteresis then tier = 1 end
                end
                if tier ~= state.desiredTier then
                    requestTier(state, tier)
                elseif not state.loading and tier ~= state.tier then
                    requestTier(state, tier)
                end
            end
        end
    end
    task.wait(0.2)
end
]==]

local SERVER_LIVE_ECOLOGY_SOURCE = [==[
local CollectionService = game:GetService("CollectionService")
local ServerStorage = game:GetService("ServerStorage")
local Workspace = game:GetService("Workspace")

local TAG = "RBLXTerrainLiveEcology"
local INTERVAL = 20
local MAX_FIRE_SPREAD_TARGETS = 12
local MAX_ACTIVE_FIRES = 8
local MAX_SEEDLINGS_PER_TILE = 5000
local liveFires = {}
local tileSeedlingCounts = setmetatable({}, {__mode = "k"})
local randomByModel = setmetatable({}, {__mode = "k"})

local function clamp(value, minimum, maximum)
    return math.max(minimum, math.min(maximum, value))
end

local function modelRandom(model)
    local random = randomByModel[model]
    if random then return random end
    local id = tostring(model:GetAttribute("RBLXTerrainPlacementId") or model.Name)
    local seed = 2166136261
    for index = 1, #id do
        seed = bit32.bxor(seed, string.byte(id, index))
        seed = (seed * 16777619) % 2147483647
    end
    random = Random.new(math.max(1, seed))
    randomByModel[model] = random
    return random
end

local function findPart(model)
    if model:IsA("BasePart") then return model end
    if model:IsA("Model") then
        local lod0 = model:FindFirstChild("RBLXTerrainLOD0")
        if lod0 then
            if lod0:IsA("BasePart") then return lod0 end
            local lod0Part = lod0:FindFirstChildWhichIsA("BasePart", true)
            if lod0Part then return lod0Part end
        end
        if model.PrimaryPart then return model.PrimaryPart end
        return model:FindFirstChildWhichIsA("BasePart", true)
    end
    return nil
end

local function setBurning(model, burning)
    local part = findPart(model)
    if not part then return end
    local fire = part:FindFirstChild("RBLXTerrainRuntimeFire")
    if burning and not fire then
        fire = Instance.new("Fire")
        fire.Name = "RBLXTerrainRuntimeFire"
        fire.Heat = 7
        fire.Size = math.max(3, math.min(12, part.Size.Magnitude * 0.25))
        fire.Parent = part
    elseif not burning and fire then
        fire:Destroy()
    end
end

local function findEnvironmentTileFolder(instance)
    local current = instance
    while current and current ~= Workspace do
        if current:IsA("Folder") and current:GetAttribute("RBLXTerrainManifestVersion") ~= nil then
            return current
        end
        current = current.Parent
    end
    return nil
end

local function taggedModelFromPart(part)
    local current = part
    while current and current ~= Workspace do
        if (current:IsA("Model") or current:IsA("BasePart"))
            and CollectionService:HasTag(current, TAG) then
            return current
        end
        current = current.Parent
    end
    return nil
end

local function trySpreadFire(source, now)
    if #liveFires >= MAX_ACTIVE_FIRES then return end
    local sourcePart = findPart(source)
    if not sourcePart then return end
    local parameters = OverlapParams.new()
    parameters.FilterType = Enum.RaycastFilterType.Exclude
    parameters.FilterDescendantsInstances = {source}
    parameters.MaxParts = 256
    local nearbyParts = Workspace:GetPartBoundsInRadius(sourcePart.Position, 18, parameters)
    local seen = {}
    local candidates = {}
    for _, part in ipairs(nearbyParts) do
        local target = taggedModelFromPart(part)
        if target and target ~= source and not seen[target] then
            seen[target] = true
            local category = target:GetAttribute("RBLXTerrainCategory")
            if (category == "tree" or category == "vegetation" or category == "riverbank")
                and not target:GetAttribute("RBLXTerrainDead")
                and not target:GetAttribute("RBLXTerrainBurning") then
                table.insert(candidates, target)
            end
        end
        if #candidates >= MAX_FIRE_SPREAD_TARGETS then break end
    end
    local random = modelRandom(source)
    for _, target in ipairs(candidates) do
        local moisture = clamp(tonumber(target:GetAttribute("RBLXTerrainWaterAvailability")) or 0.5, 0, 1)
        local dryness = clamp(tonumber(Workspace:GetAttribute("RBLXTerrainClimateDryness")) or 0, 0, 1)
        local pressure = clamp(tonumber(Workspace:GetAttribute("RBLXTerrainFirePressure")) or 0, 0, 1)
        local probability = clamp((0.08 + 0.32 * dryness + 0.35 * pressure) * (1 - 0.55 * moisture), 0, 0.85)
        if random:NextNumber() < probability then
            target:SetAttribute("RBLXTerrainBurning", true)
            target:SetAttribute("RBLXTerrainBurnUntil", now + random:NextNumber(18, 35))
            table.insert(liveFires, target)
            if #liveFires >= MAX_ACTIVE_FIRES then break end
        end
    end
end

local function tryCreateSeedling(parentModel, now)
    local category = parentModel:GetAttribute("RBLXTerrainCategory")
    if category ~= "tree" then return end
    local generation = tonumber(parentModel:GetAttribute("RBLXTerrainSeedlingGeneration")) or 0
    local maximumGenerations = tonumber(parentModel:GetAttribute("RBLXTerrainSeedDispersalGenerations")) or 3
    if generation >= maximumGenerations then return end
    local probability = clamp(tonumber(parentModel:GetAttribute("RBLXTerrainSeedDispersalProbability")) or 0.32, 0, 1)
    if modelRandom(parentModel):NextNumber() >= probability * 0.00002 then return end

    local tile = findEnvironmentTileFolder(parentModel)
    if not tile then return end
    local count = tileSeedlingCounts[tile]
    if count == nil then
        count = 0
        for _, instance in ipairs(tile:GetDescendants()) do
            if instance:GetAttribute("RBLXTerrainSeedling") == true then count += 1 end
        end
        tileSeedlingCounts[tile] = count
    end
    local maximum = tonumber(parentModel:GetAttribute("RBLXTerrainMaxSeedlings")) or MAX_SEEDLINGS_PER_TILE
    if count >= math.min(MAX_SEEDLINGS_PER_TILE, maximum) then return end

    local assetKey = parentModel:GetAttribute("RBLXTerrainAssetKey")
    if type(assetKey) ~= "string" or assetKey == "" then return end
    local folder = ServerStorage:FindFirstChild("RBLXTerrainAssets")
    local template = folder and folder:FindFirstChild(assetKey)
    if not template
        or (not template:IsA("Model") and not template:IsA("BasePart"))
        or not template.Archivable then return end
    local sourcePart = findPart(parentModel)
    if not sourcePart then return end

    local random = modelRandom(parentModel)
    local angle = random:NextNumber(0, math.pi * 2)
    local distance = random:NextNumber(8, 36)
    local candidate = sourcePart.Position + Vector3.new(math.cos(angle) * distance, 36, math.sin(angle) * distance)
    local origin = parentModel:GetAttribute("RBLXTerrainSeedOrigin")
    if typeof(origin) ~= "Vector3" then origin = sourcePart.Position end
    local maximumDistance = math.max(8, tonumber(parentModel:GetAttribute("RBLXTerrainSeedDispersalDistance")) or 48)
    local rayParameters = RaycastParams.new()
    rayParameters.FilterType = Enum.RaycastFilterType.Exclude
    rayParameters.FilterDescendantsInstances = {parentModel}
    local hit = Workspace:Raycast(candidate, Vector3.new(0, -100, 0), rayParameters)
    if not hit or hit.Normal.Y < 0.45 then return end
    local flatOffset = Vector3.new(hit.Position.X - origin.X, 0, hit.Position.Z - origin.Z)
    if flatOffset.Magnitude > maximumDistance then return end

    local seedling = template:Clone()
    if seedling:IsA("Model") then
        local collisionProxy = seedling:FindFirstChild("RBLXTerrainCollision")
        if collisionProxy then collisionProxy:Destroy() end
        for _, name in ipairs({"RBLXTerrainLOD1", "RBLXTerrainLOD2"}) do
            local inactive = seedling:FindFirstChild(name)
            if inactive then inactive:Destroy() end
        end
    end
    local scale = math.max(0.15, (tonumber(parentModel:GetAttribute("RBLXTerrainBaseScale")) or 1) * 0.24)
    if seedling:IsA("Model") then
        seedling:ScaleTo(scale)
    else
        seedling.Size = template.Size * scale
    end
    seedling:PivotTo(CFrame.new(hit.Position) * CFrame.Angles(0, random:NextNumber(0, math.pi * 2), 0))
    seedling.Name = tostring(assetKey) .. "_RuntimeSeedling"
    seedling:SetAttribute("RBLXTerrainGenerated", true)
    seedling:SetAttribute("RBLXTerrainAssetKey", assetKey)
    seedling:SetAttribute("RBLXTerrainCategory", "tree")
    seedling:SetAttribute("RBLXTerrainSeedling", true)
    seedling:SetAttribute("RBLXTerrainSeedlingGeneration", generation + 1)
    seedling:SetAttribute("RBLXTerrainAgeYears", 0)
    seedling:SetAttribute("RBLXTerrainGrowth", 0.02)
    seedling:SetAttribute("RBLXTerrainHealth", 0.75)
    seedling:SetAttribute("RBLXTerrainBaseScale", scale / (0.62 + 0.38 * 0.02))
    seedling:SetAttribute("RBLXTerrainLastScale", scale)
    seedling:SetAttribute("RBLXTerrainPlacementId",
        tostring(parentModel:GetAttribute("RBLXTerrainPlacementId") or parentModel.Name) .. ":seedling:" .. tostring(count + 1))
    seedling:SetAttribute("RBLXTerrainSoilNutrient", tonumber(parentModel:GetAttribute("RBLXTerrainSoilNutrient")) or 0.5)
    seedling:SetAttribute("RBLXTerrainWaterAvailability", tonumber(parentModel:GetAttribute("RBLXTerrainWaterAvailability")) or 0.5)
    seedling:SetAttribute("RBLXTerrainRuntimeSeed", true)
    seedling:SetAttribute("RBLXTerrainSeedOrigin", origin)
    seedling:SetAttribute("RBLXTerrainSeedDispersalDistance", maximumDistance)
    seedling:SetAttribute("RBLXTerrainSeedDispersalProbability", probability)
    seedling:SetAttribute("RBLXTerrainSeedDispersalGenerations", maximumGenerations)
    seedling:SetAttribute("RBLXTerrainMaxSeedlings", maximum)
    local seedlingParts = {}
    if seedling:IsA("BasePart") then
        table.insert(seedlingParts, seedling)
    end
    for _, descendant in ipairs(seedling:GetDescendants()) do
        if descendant:IsA("BasePart") then
            table.insert(seedlingParts, descendant)
        end
    end
    for _, part in ipairs(seedlingParts) do
        part.Anchored = true
        if part.Name ~= "RBLXTerrainLOD0" then
            part.CanQuery = true
        end
    end
    local parent = parentModel.Parent
    seedling.Parent = parent
    CollectionService:AddTag(seedling, TAG)
    tileSeedlingCounts[tile] = count + 1
end

local function updateModel(model, now, dryness)
    if not model.Parent then
        randomByModel[model] = nil
        return
    end
    local category = model:GetAttribute("RBLXTerrainCategory")
    if category ~= "tree" and category ~= "vegetation" and category ~= "riverbank" then return end
    if model:GetAttribute("RBLXTerrainDead") == true then
        model:SetAttribute("RBLXTerrainFireEvent", false)
        model:SetAttribute("RBLXTerrainBurning", false)
        setBurning(model, false)
        return
    end

    local health = clamp(tonumber(model:GetAttribute("RBLXTerrainHealth")) or 0.75, 0, 1)
    local growth = clamp(tonumber(model:GetAttribute("RBLXTerrainGrowth")) or 0, 0, 1)
    local soil = clamp(tonumber(model:GetAttribute("RBLXTerrainSoilNutrient")) or 0.5, 0, 1)
    local water = clamp(tonumber(model:GetAttribute("RBLXTerrainWaterAvailability")) or 0.5, 0, 1)
    local stress = clamp(dryness * (1 - water) * (1.1 - soil * 0.45), 0, 1)
    local firePressure = clamp(tonumber(Workspace:GetAttribute("RBLXTerrainFirePressure")) or 0, 0, 1)
    local previousTick = tonumber(model:GetAttribute("RBLXTerrainRuntimeLastTick")) or now
    local elapsedMinutes = clamp((now - previousTick) / 60, 0, 10)
    model:SetAttribute("RBLXTerrainRuntimeLastTick", now)

    local healthDelta = (0.0025 * (soil + water) - 0.0035 * stress) * elapsedMinutes
    if model:GetAttribute("RBLXTerrainBurning") == true then
        healthDelta -= 0.08 * elapsedMinutes
        if now >= (tonumber(model:GetAttribute("RBLXTerrainBurnUntil")) or now) then
            model:SetAttribute("RBLXTerrainBurning", false)
            model:SetAttribute("RBLXTerrainFireEvent", false)
            model:SetAttribute("RBLXTerrainDead", true)
            model:SetAttribute("RBLXTerrainBurnUntil", nil)
            setBurning(model, false)
            health = 0
        end
    end
    health = clamp(health + healthDelta, 0, 1)
    growth = clamp(growth + (0.0015 * soil * water - 0.001 * stress) * elapsedMinutes, 0, 1)
    model:SetAttribute("RBLXTerrainHealth", health)
    model:SetAttribute("RBLXTerrainGrowth", growth)
    model:SetAttribute("RBLXTerrainDroughtStress", stress)
    model:SetAttribute("RBLXTerrainAgeYears",
        math.max(0, (tonumber(model:GetAttribute("RBLXTerrainAgeYears")) or 0) + elapsedMinutes / 525600))
    local scale = tonumber(model:GetAttribute("RBLXTerrainBaseScale")) or 1
    local currentScale = math.max(0.1, scale * (0.62 + 0.38 * growth))
    if model:IsA("Model") then
        pcall(function() model:ScaleTo(currentScale) end)
    elseif model:IsA("BasePart") then
        local ratio = currentScale / math.max(0.01, tonumber(model:GetAttribute("RBLXTerrainLastScale")) or currentScale)
        model.Size = model.Size * ratio
    end
    model:SetAttribute("RBLXTerrainLastScale", currentScale)

    if health <= 0.02 and model:GetAttribute("RBLXTerrainDead") ~= true then
        model:SetAttribute("RBLXTerrainDead", true)
        model:SetAttribute("RBLXTerrainFireEvent", false)
        setBurning(model, false)
    end

    local alive = health > 0.02 and model:GetAttribute("RBLXTerrainDead") ~= true
    if model:GetAttribute("RBLXTerrainDead") == true then
        model:SetAttribute("RBLXTerrainFireEvent", false)
    end
    if alive and firePressure > 0 and dryness > 0.35
        and model:GetAttribute("RBLXTerrainBurning") ~= true
        and #liveFires < MAX_ACTIVE_FIRES
        and modelRandom(model):NextNumber() < firePressure * dryness * 0.00002 then
        model:SetAttribute("RBLXTerrainBurning", true)
        model:SetAttribute("RBLXTerrainBurnUntil", now + 25)
        table.insert(liveFires, model)
    end
    if alive and model:GetAttribute("RBLXTerrainFireEvent") == true
        and model:GetAttribute("RBLXTerrainBurning") ~= true then
        -- Fire events are one-shot inputs from the offline snapshot or game logic.
        model:SetAttribute("RBLXTerrainFireEvent", false)
        model:SetAttribute("RBLXTerrainBurning", true)
        model:SetAttribute("RBLXTerrainBurnUntil", now + 25)
        table.insert(liveFires, model)
    end
    if model:GetAttribute("RBLXTerrainBurning") == true and alive then
        setBurning(model, true)
        trySpreadFire(model, now)
    elseif not alive and model:GetAttribute("RBLXTerrainBurning") == true then
        model:SetAttribute("RBLXTerrainBurning", false)
        setBurning(model, false)
    end
    if health > 0.45 and growth > 0.45 and not model:GetAttribute("RBLXTerrainDead") then
        tryCreateSeedling(model, now)
    end
end

while true do
    local now = os.clock()
    local dryness = clamp(tonumber(Workspace:GetAttribute("RBLXTerrainClimateDryness")) or 0, 0, 1)
    local tagged = CollectionService:GetTagged(TAG)
    for firstIndex = 1, #tagged, 64 do
        local lastIndex = math.min(#tagged, firstIndex + 63)
        for index = firstIndex, lastIndex do
            updateModel(tagged[index], now, dryness)
        end
        if lastIndex < #tagged then
            task.wait()
        end
    end
    local active = {}
    for _, model in ipairs(liveFires) do
        if model.Parent and model:GetAttribute("RBLXTerrainBurning") == true then
            table.insert(active, model)
        end
    end
    liveFires = active
    task.wait(INTERVAL)
end
]==]

local function ensureLiveEcologyController()
    local existing = ServerScriptService:FindFirstChild("RBLXTerrainLiveEcology")
    if existing and (
        not existing:IsA("Script") or existing:GetAttribute("RBLXTerrainGenerated") ~= true
    ) then
        error("ServerScriptService.RBLXTerrainLiveEcology already exists and is not managed by RBLX Terrain Studio.")
    end
    local controller = existing
    if not controller then
        controller = Instance.new("Script")
        controller.Name = "RBLXTerrainLiveEcology"
        controller:SetAttribute("RBLXTerrainGenerated", true)
        controller.Enabled = false
        controller.Source = SERVER_LIVE_ECOLOGY_SOURCE
        controller.Parent = ServerScriptService
        controller.Enabled = true
        environmentWriteCount += 1
    else
        controller.Source = SERVER_LIVE_ECOLOGY_SOURCE
    end
    return controller
end

local function ensureEnvironmentLodController()
    local scripts = StarterPlayer:FindFirstChildOfClass("StarterPlayerScripts")
    if not scripts then
        error("StarterPlayer has no StarterPlayerScripts container. Add StarterPlayerScripts under StarterPlayer in Explorer and retry environment placement.")
    end
    local existing = scripts:FindFirstChild("RBLXTerrainEnvironmentLODController")
    if existing and (
        not existing:IsA("LocalScript") or existing:GetAttribute("RBLXTerrainGenerated") ~= true
    ) then
        error("StarterPlayerScripts.RBLXTerrainEnvironmentLODController already exists and is not managed by the terrain plugin.")
    end
    local controller = existing
    if not controller then
        controller = Instance.new("LocalScript")
        controller.Name = "RBLXTerrainEnvironmentLODController"
        controller:SetAttribute("RBLXTerrainGenerated", true)
        controller.Source = CLIENT_ENVIRONMENT_LOD_CONTROLLER_SOURCE
        controller.Parent = scripts
        environmentWriteCount += 1
    else
        controller.Source = CLIENT_ENVIRONMENT_LOD_CONTROLLER_SOURCE
    end
    return controller
end

local function collectEnvironmentLodParts(group)
    local parts = {}
    if group:IsA("BasePart") then table.insert(parts, group) end
    for _, descendant in ipairs(group:GetDescendants()) do
        if descendant:IsA("BasePart") then table.insert(parts, descendant) end
    end
    return parts
end

local ENVIRONMENT_COLLISION_CELL_STUDS = 48
local ENVIRONMENT_COLLISION_MAX_CELLS_PER_PART = 256

local function collectEnvironmentCollisionParts(instance)
    local root = instance
    if instance:IsA("Model") then
        local collision = instance:FindFirstChild("RBLXTerrainCollision")
        local lod0 = instance:FindFirstChild("RBLXTerrainLOD0")
        if collision then
            root = collision
        elseif lod0 then
            root = lod0
        end
    end
    local parts = {}
    if root:IsA("BasePart") and root:GetAttribute("RBLXTerrainCollisionIgnore") ~= true then
        table.insert(parts, root)
    end
    for _, descendant in ipairs(root:GetDescendants()) do
        if descendant:IsA("BasePart") and descendant:GetAttribute("RBLXTerrainCollisionIgnore") ~= true then
            table.insert(parts, descendant)
        end
    end
    return parts
end

local function environmentPartOBB(part)
    local frame = part.CFrame
    local half = part.Size * 0.5
    local axes = {frame.RightVector, frame.UpVector, frame.LookVector}
    local extent = Vector3.new(
        math.abs(axes[1].X) * half.X + math.abs(axes[2].X) * half.Y + math.abs(axes[3].X) * half.Z,
        math.abs(axes[1].Y) * half.X + math.abs(axes[2].Y) * half.Y + math.abs(axes[3].Y) * half.Z,
        math.abs(axes[1].Z) * half.X + math.abs(axes[2].Z) * half.Y + math.abs(axes[3].Z) * half.Z
    )
    return {
        part = part,
        center = frame.Position,
        axes = axes,
        half = half,
        minimum = frame.Position - extent,
        maximum = frame.Position + extent,
    }
end

local function obbIntersectsEnvironment(left, right, margin)
    local delta = right.center - left.center
    local function separates(axis)
        local magnitude = axis.Magnitude
        if magnitude < 1e-6 then return false end
        local unit = axis / magnitude
        local leftRadius =
            math.abs(unit:Dot(left.axes[1])) * left.half.X +
            math.abs(unit:Dot(left.axes[2])) * left.half.Y +
            math.abs(unit:Dot(left.axes[3])) * left.half.Z
        local rightRadius =
            math.abs(unit:Dot(right.axes[1])) * right.half.X +
            math.abs(unit:Dot(right.axes[2])) * right.half.Y +
            math.abs(unit:Dot(right.axes[3])) * right.half.Z
        return math.abs(delta:Dot(unit)) >= leftRadius + rightRadius + margin
    end
    for _, axis in ipairs(left.axes) do
        if separates(axis) then return false end
    end
    for _, axis in ipairs(right.axes) do
        if separates(axis) then return false end
    end
    for _, leftAxis in ipairs(left.axes) do
        for _, rightAxis in ipairs(right.axes) do
            if separates(leftAxis:Cross(rightAxis)) then return false end
        end
    end
    return true
end

local function environmentOBBCellKeys(box, padding)
    local cell = ENVIRONMENT_COLLISION_CELL_STUDS
    local margin = math.max(0, tonumber(padding) or 0)
    local minX = math.floor((box.minimum.X - margin) / cell)
    local minY = math.floor((box.minimum.Y - margin) / cell)
    local minZ = math.floor((box.minimum.Z - margin) / cell)
    local maxX = math.floor((box.maximum.X + margin) / cell)
    local maxY = math.floor((box.maximum.Y + margin) / cell)
    local maxZ = math.floor((box.maximum.Z + margin) / cell)
    local volume = (maxX - minX + 1) * (maxY - minY + 1) * (maxZ - minZ + 1)
    if volume > ENVIRONMENT_COLLISION_MAX_CELLS_PER_PART then return nil end
    local keys = {}
    for x = minX, maxX do
        for y = minY, maxY do
            for z = minZ, maxZ do
                table.insert(keys, tostring(x) .. ":" .. tostring(y) .. ":" .. tostring(z))
            end
        end
    end
    return keys
end

local function environmentCollisionOverlaps(candidateBoxes, buckets, largeBoxes, allBoxes, margin)
    for _, candidate in ipairs(candidateBoxes) do
        local seen = {}
        local keys = environmentOBBCellKeys(candidate, margin)
        local possible = {}
        if keys then
            for _, box in ipairs(largeBoxes) do
                if not seen[box] then
                    seen[box] = true
                    table.insert(possible, box)
                end
            end
            for _, key in ipairs(keys) do
                for _, box in ipairs(buckets[key] or {}) do
                    if not seen[box] then
                        seen[box] = true
                        table.insert(possible, box)
                    end
                end
            end
        else
            possible = allBoxes
        end
        for _, other in ipairs(possible) do
            if obbIntersectsEnvironment(candidate, other, margin) then
                return true
            end
        end
    end
    return false
end

local function insertEnvironmentCollisionBoxes(boxes, buckets, largeBoxes, allBoxes)
    for _, box in ipairs(boxes) do
        table.insert(allBoxes, box)
        local keys = environmentOBBCellKeys(box)
        if not keys then
            table.insert(largeBoxes, box)
        else
            for _, key in ipairs(keys) do
                local bucket = buckets[key]
                if not bucket then
                    bucket = {}
                    buckets[key] = bucket
                end
                table.insert(bucket, box)
            end
        end
    end
end

local function buildEnvironmentCollisionBoxes(instance)
    local boxes = {}
    for _, part in ipairs(collectEnvironmentCollisionParts(instance)) do
        table.insert(boxes, environmentPartOBB(part))
    end
    return boxes
end

getCustomEnvironmentLodGroups = function(template)
    if not template:IsA("Model") then return false end
    local names = {"RBLXTerrainLOD0", "RBLXTerrainLOD1", "RBLXTerrainLOD2"}
    local found = 0
    for _, name in ipairs(names) do if template:FindFirstChild(name) then found += 1 end end
    if found == 0 then return false end
    if found ~= 3 then
        error(template:GetFullName() .. " has an incomplete custom LOD chain. Add all three child Models RBLXTerrainLOD0/1/2 or remove the partial chain.")
    end
    for _, name in ipairs(names) do
        local group = template:FindFirstChild(name)
        if not group:IsA("Model") and not group:IsA("BasePart") then
            error(template:GetFullName() .. "/" .. name .. " must be a Model or BasePart.")
        end
        if #collectEnvironmentLodParts(group) == 0 then
            error(template:GetFullName() .. "/" .. name .. " has no renderable BaseParts.")
        end
    end
    return true
end

local function publishEnvironmentLodAssets()
    local assetFolder = ServerStorage:FindFirstChild("RBLXTerrainAssets")
    if not assetFolder or not assetFolder:IsA("Folder") then
        error("Create ServerStorage/RBLXTerrainAssets and add environment templates first.")
    end
    local creatorTypeText = string.lower(string.gsub(assetCreatorTypeInput.Text, "%s+", ""))
    local creatorType = creatorTypeText == "group" and Enum.AssetCreatorType.Group
        or creatorTypeText == "user" and Enum.AssetCreatorType.User
        or nil
    if not creatorType then error("Asset creator type must be User or Group.") end
    local creatorIdText = string.gsub(assetCreatorIdInput.Text, "%s+", "")
    local creatorId = nil
    if creatorIdText ~= "" then
        creatorId = tonumber(creatorIdText)
        if not creatorId or creatorId <= 0 or creatorId % 1 ~= 0 then
            error("Creator ID must be a positive whole number.")
        end
    elseif creatorType == Enum.AssetCreatorType.Group then
        error("A Group creator requires an explicit group ID.")
    end

    local templates = assetFolder:GetChildren()
    table.sort(templates, function(left, right) return left.Name < right.Name end)
    local published = 0
    local alreadyRegistered = 0
    local eligible = 0
    for _, template in ipairs(templates) do
        if cancelRequested then
            setStatus(string.format("Environment LOD publishing cancelled after %d new assets. Uploaded assets remain in the creator inventory.", published))
            return
        end
        if getCustomEnvironmentLodGroups(template) then
            eligible += 1
            for tier = 0, 2 do
                local attributeName = "RBLXTerrainEnvironmentLODAsset" .. tostring(tier)
                local registeredId = tonumber(template:GetAttribute(attributeName))
                if registeredId and registeredId > 0 then
                    alreadyRegistered += 1
                else
                    local sourceGroup = template:FindFirstChild("RBLXTerrainLOD" .. tostring(tier))
                    local wrapper = Instance.new("Model")
                    wrapper.Name = template.Name .. "_LOD" .. tostring(tier)
                    local copy = sourceGroup:Clone()
                    copy.Parent = wrapper
                    wrapper:PivotTo(template:GetPivot())
                    local options = {
                        Name = string.sub("RBLX Terrain " .. template.Name .. " LOD" .. tostring(tier), 1, 50),
                        Description = "RBLX Terrain Studio authored environment LOD tier " .. tostring(tier),
                        CreatorType = creatorType,
                        IsPackage = false,
                    }
                    if creatorId then options.CreatorId = creatorId end
                    local ok, content = pcall(function()
                        return AssetService:CreatePlatformContentAsync(wrapper, Enum.AssetType.Model, options)
                    end)
                    wrapper:Destroy()
                    if not ok then
                        error("Could not publish " .. template.Name .. " LOD" .. tostring(tier) ..
                            ". Check Studio asset-creation permission, creator rights and asset moderation: " .. tostring(content))
                    end
                    local uriOk, uri = pcall(function() return content.Uri end)
                    local idText = uriOk and type(uri) == "string" and string.match(uri, "^rbxassetid://(%d+)") or nil
                    local assetId = tonumber(idText)
                    if not assetId or assetId <= 0 then
                        error("Roblox returned an unrecognized Model asset URI for " .. template.Name .. " LOD" .. tostring(tier))
                    end
                    template:SetAttribute(attributeName, assetId)
                    environmentWriteCount += 1
                    published += 1
                    setStatus(string.format("Published %d custom environment LOD asset(s); processing %s tier %d.", published, template.Name, tier))
                end
            end
        end
    end
    if eligible == 0 then
        error("No templates with complete RBLXTerrainLOD0/1/2 groups were found.")
    end
    setStatus(string.format(
        "Environment LOD assets ready: %d template(s), %d new Model asset(s), %d existing registrations reused. Clear a template's RBLXTerrainEnvironmentLODAsset0/1/2 attribute to republish that tier.",
        eligible, published, alreadyRegistered
    ))
end

local function placeEnvironmentInstances(data)
    local manifest = data.environment
    if not manifest then
        error("No Instances.json is loaded. Select it with the six terrain package files.")
    end
    if #manifest.instances == 0 then
        setStatus("Instances.json contains no placements for this tile.")
        return
    end

    local assetFolder = ServerStorage:FindFirstChild("RBLXTerrainAssets")
    if not assetFolder or not assetFolder:IsA("Folder") then
        error("Create ServerStorage/RBLXTerrainAssets and add the required Model or BasePart templates listed in EnvironmentAssets.json.")
    end

    local templates = {}
    local templateCustomLod = {}
    local hasCustomEnvironmentLod = false
    for _, assetKey in ipairs(manifest.asset_library.asset_keys) do
        local template = assetFolder:FindFirstChild(assetKey)
        if not template then
            error("Missing environment template ServerStorage/RBLXTerrainAssets/" .. assetKey)
        end
        if not template:IsA("Model") and not template:IsA("BasePart") then
            error("Environment template " .. assetKey .. " must be a Model or BasePart")
        end
        if not template.Archivable then
            error("Environment template " .. assetKey .. " must have Archivable enabled")
        end
        templates[assetKey] = template
        local hasCustomLod = getCustomEnvironmentLodGroups(template)
        templateCustomLod[assetKey] = hasCustomLod
        hasCustomEnvironmentLod = hasCustomEnvironmentLod or hasCustomLod
    end
    local environmentLod = manifest.generation.lod or {}
    local ecologySettings = manifest.generation.ecology or {}
    if ecologySettings.runtime_enabled == true then
        ensureLiveEcologyController()
    end
    if environmentLod.enabled and hasCustomEnvironmentLod then
        for _, assetKey in ipairs(manifest.asset_library.asset_keys) do
            if templateCustomLod[assetKey] then
                for tier = 0, 2 do
                    local assetId = tonumber(templates[assetKey]:GetAttribute(
                        "RBLXTerrainEnvironmentLODAsset" .. tostring(tier)
                    ))
                    if not assetId or assetId <= 0 then
                        error("Publish custom environment LOD Model assets before placing " .. assetKey ..
                            ". Use the Studio companion's Publish custom environment LOD assets action.")
                    end
                end
            end
        end
        ensureEnvironmentLodController()
    end

    local tileName = manifest.tile.name
    local environmentRoot = workspace:FindFirstChild("RBLX_Environment")
    if environmentRoot and not environmentRoot:IsA("Folder") then
        error("Workspace.RBLX_Environment already exists and is not a Folder")
    end

    local tileFolder = environmentRoot and environmentRoot:FindFirstChild(tileName)
    if tileFolder and (
        not tileFolder:IsA("Folder") or
        tileFolder:GetAttribute("RBLXTerrainGenerated") ~= true
    ) then
        error("Workspace.RBLX_Environment/" .. tileName ..
            " already exists but is not a generated environment folder. Rename or remove it before importing.")
    end

    local newRoot = nil
    if not environmentRoot then
        newRoot = Instance.new("Folder")
        newRoot.Name = "RBLX_Environment"
        newRoot:SetAttribute("RBLXTerrainGenerated", true)
        newRoot.Parent = workspace
        environmentRoot = newRoot
        environmentWriteCount += 1
    end
    if tileFolder then
        tileFolder:Destroy()
        environmentWriteCount += 1
    end

    tileFolder = Instance.new("Folder")
    tileFolder.Name = tileName
    tileFolder:SetAttribute("RBLXTerrainGenerated", true)
    tileFolder:SetAttribute("RBLXTerrainManifestVersion", manifest.format_version)
    tileFolder:SetAttribute("RBLXTerrainSeed", tonumber(manifest.generation.seed) or 0)
    tileFolder.Parent = environmentRoot
    environmentWriteCount += 1

    local total = #manifest.instances
    local placed = 0
    local batchSize = 100
    local spatialSectorSize = 256
    local spatialSectors = {}
    local spatialSectorCount = 0
    local collisionConfig = manifest.generation.collision or {}
    local useThreeDimensionalCollision =
        collisionConfig.enabled == true and collisionConfig.deferred_to_studio == true
    local collisionMargin = tonumber(collisionConfig.margin_studs) or 1
    local collisionBuckets = {}
    local largeCollisionBoxes = {}
    local acceptedCollisionBoxes = {}
    local rejectedByThreeDimensionalCollision = 0
    -- Include placements from already imported neighboring tile folders so
    -- the per-tile Studio pass also catches overlaps across tile boundaries.
    if useThreeDimensionalCollision then
        for _, existingTile in ipairs(environmentRoot:GetChildren()) do
            if existingTile ~= tileFolder
                and existingTile:IsA("Folder")
                and existingTile:GetAttribute("RBLXTerrainGenerated") == true then
                for _, existingPlacement in ipairs(existingTile:GetDescendants()) do
                    if existingPlacement:IsA("Model")
                        and existingPlacement:GetAttribute("RBLXTerrainGenerated") == true
                        and existingPlacement:GetAttribute("RBLXTerrainAssetKey") ~= nil then
                        insertEnvironmentCollisionBoxes(
                            buildEnvironmentCollisionBoxes(existingPlacement),
                            collisionBuckets, largeCollisionBoxes, acceptedCollisionBoxes
                        )
                    end
                end
            end
        end
    end
    for index, placement in ipairs(manifest.instances) do
        if cancelRequested then
            importCancelled = true
            setStatus(string.format(
                "Environment placement cancelled after %d/%d instances. One Studio Undo reverts this tile import.",
                placed, total
            ))
            break
        end
        local template = templates[placement.asset_key]
        local clone = template:Clone()
        clone.Name = placement.asset_key .. "_" .. tostring(index)
        stripRuntimeScripts(clone)
        anchorEnvironmentParts(clone)
        local scale = placement.scale
        local target = environmentPlacementCFrame(placement)
        if clone:IsA("Model") then
            clone:ScaleTo(scale)
            local hasCustomLod = templateCustomLod[placement.asset_key]
            local customLodEnabled = environmentLod.enabled and hasCustomLod
            if customLodEnabled then
                local boundsCFrame, boundsSize = clone:GetBoundingBox()
                local pivot = clone:GetPivot()
                clone:SetAttribute("RBLXTerrainEnvironmentLODScale", scale)
                clone:SetAttribute("RBLXTerrainEnvironmentLODBoundsRadius", boundsSize.Magnitude * 0.5)
                clone:SetAttribute(
                    "RBLXTerrainEnvironmentLODCenterOffset",
                    pivot:PointToObjectSpace(boundsCFrame.Position)
                )
                for tier = 0, 2 do
                    local assetId = tonumber(template:GetAttribute(
                        "RBLXTerrainEnvironmentLODAsset" .. tostring(tier)
                    ))
                    clone:SetAttribute("RBLXTerrainEnvironmentLODAsset" .. tostring(tier), assetId)
                end
                for _, name in ipairs({"RBLXTerrainLOD1", "RBLXTerrainLOD2"}) do
                    local inactive = clone:FindFirstChild(name)
                    if inactive then inactive:Destroy() end
                end
            elseif hasCustomLod then
                for _, name in ipairs({"RBLXTerrainLOD1", "RBLXTerrainLOD2"}) do
                    local inactive = clone:FindFirstChild(name)
                    if inactive then inactive:Destroy() end
                end
            end
            local requestedLod = customLodEnabled
                and Enum.ModelLevelOfDetail.Disabled
                or Enum.ModelLevelOfDetail.SLIM
            pcall(function()
                clone.LevelOfDetail = requestedLod
                clone.ModelStreamingMode = Enum.ModelStreamingMode.Atomic
            end)
        else
            clone.Size = clone.Size * scale
        end
        for _, part in ipairs(clone:GetDescendants()) do
            if part:IsA("MeshPart") then
                pcall(function()
                    part.RenderFidelity = Enum.RenderFidelity.Automatic
                end)
            end
        end
        if clone:IsA("MeshPart") then
            pcall(function()
                clone.RenderFidelity = Enum.RenderFidelity.Automatic
            end)
        end
        clone:PivotTo(target)
        local candidateCollisionBoxes = {}
        if useThreeDimensionalCollision then
            candidateCollisionBoxes = buildEnvironmentCollisionBoxes(clone)
            if environmentCollisionOverlaps(
                candidateCollisionBoxes, collisionBuckets, largeCollisionBoxes,
                acceptedCollisionBoxes, collisionMargin
            ) then
                clone:Destroy()
                rejectedByThreeDimensionalCollision += 1
                continue
            end
        end
        clone:SetAttribute("RBLXTerrainGenerated", true)
        clone:SetAttribute("RBLXTerrainAssetKey", placement.asset_key)
        clone:SetAttribute("RBLXTerrainCategory", placement.category)
        clone:SetAttribute("RBLXTerrainBiome", tostring(placement.biome or "UNKNOWN"))
        clone:SetAttribute("RBLXTerrainPlacementId", placement.id)
        if clone:IsA("Model") and templateCustomLod[placement.asset_key] and environmentLod.enabled then
            clone:SetAttribute("RBLXTerrainEnvironmentLODMedium",
                tonumber(environmentLod.custom_medium_distance_studs) or 320)
            clone:SetAttribute("RBLXTerrainEnvironmentLODLow",
                tonumber(environmentLod.custom_low_distance_studs) or 900)
            clone:SetAttribute("RBLXTerrainEnvironmentLODHysteresis",
                tonumber(environmentLod.custom_hysteresis_studs) or 40)
            CollectionService:AddTag(clone, "RBLXTerrainEnvironmentLODGroup")
        end
        if ecologySettings.runtime_enabled == true and placement.ecology then
            local growth = math.max(0, math.min(1, tonumber(placement.ecology.growth) or 0))
            clone:SetAttribute("RBLXTerrainRuntimeEcology", true)
            clone:SetAttribute("RBLXTerrainBaseScale", scale / math.max(0.62, 0.62 + 0.38 * growth))
            clone:SetAttribute("RBLXTerrainLastScale", scale)
            clone:SetAttribute("RBLXTerrainSeedDispersalProbability", tonumber(ecologySettings.seed_dispersal_probability) or 0.32)
            clone:SetAttribute("RBLXTerrainSeedDispersalGenerations", tonumber(ecologySettings.seed_dispersal_generations_requested) or 3)
            clone:SetAttribute("RBLXTerrainMaxSeedlings", tonumber(ecologySettings.max_seedlings_per_tile) or 5000)
            clone:SetAttribute("RBLXTerrainSeedOrigin", clone:GetPivot().Position)
            clone:SetAttribute("RBLXTerrainSeedDispersalDistance", tonumber(ecologySettings.seed_dispersal_distance_studs) or 48)
        end
        if placement.ecology then
            clone:SetAttribute("RBLXTerrainAgeYears", placement.ecology.age_years)
            clone:SetAttribute("RBLXTerrainGrowth", placement.ecology.growth)
            clone:SetAttribute("RBLXTerrainHealth", placement.ecology.health)
            clone:SetAttribute("RBLXTerrainBiomass", placement.ecology.biomass)
            clone:SetAttribute("RBLXTerrainShade", placement.ecology.shade)
            if placement.ecology.soil_nutrient ~= nil then
                clone:SetAttribute("RBLXTerrainSoilNutrient", placement.ecology.soil_nutrient)
            end
            if placement.ecology.water_availability ~= nil then
                clone:SetAttribute("RBLXTerrainWaterAvailability", placement.ecology.water_availability)
            end
            if placement.ecology.drought_stress ~= nil then
                clone:SetAttribute("RBLXTerrainDroughtStress", placement.ecology.drought_stress)
            end
            clone:SetAttribute("RBLXTerrainFireEvent", placement.ecology.fire_event == true)
            clone:SetAttribute("RBLXTerrainSeedling", placement.ecology.seedling == true)
            if placement.ecology.canopy_cover ~= nil then
                clone:SetAttribute("RBLXTerrainCanopyCover", placement.ecology.canopy_cover)
            end
            if placement.ecology.decay ~= nil then
                clone:SetAttribute("RBLXTerrainDecay", placement.ecology.decay)
            end
        end
        if placement.collision_radius_studs then
            clone:SetAttribute("RBLXTerrainCollisionRadiusStuds", placement.collision_radius_studs)
        end
        if placement.environmental_context then
            local context = placement.environmental_context
            for sourceKey, attributeName in pairs({
                moisture = "RBLXTerrainMoisture",
                water_proximity = "RBLXTerrainWaterProximity",
                snow_cover = "RBLXTerrainSnowCover",
                glacier_ice = "RBLXTerrainGlacierIce",
                vegetation_coverage = "RBLXTerrainVegetationCoverage",
                biome_transition = "RBLXTerrainBiomeTransition",
                geology_id = "RBLXTerrainGeologyId",
            }) do
                local value = context[sourceKey]
                if type(value) == "number" then
                    clone:SetAttribute(attributeName, value)
                end
            end
            if type(context.biome_blend) == "table" then
                clone:SetAttribute("RBLXTerrainBiomeBlend", HttpService:JSONEncode(context.biome_blend))
            end
        end
        local worldPosition = target.Position
        local sectorX = math.floor(worldPosition.X / spatialSectorSize)
        local sectorZ = math.floor(worldPosition.Z / spatialSectorSize)
        local sectorKey = tostring(sectorX) .. ":" .. tostring(sectorZ)
        local sector = spatialSectors[sectorKey]
        if not sector then
            sector = Instance.new("Model")
            sector.Name = string.format("Sector_X%d_Z%d", sectorX, sectorZ)
            sector:SetAttribute("RBLXTerrainGenerated", true)
            sector:SetAttribute("RBLXTerrainSpatialSector", true)
            sector:SetAttribute("RBLXTerrainSectorX", sectorX)
            sector:SetAttribute("RBLXTerrainSectorZ", sectorZ)
            sector:SetAttribute("RBLXTerrainSectorSizeStuds", spatialSectorSize)
            pcall(function()
                sector.ModelStreamingMode = Enum.ModelStreamingMode.Atomic
                sector.LevelOfDetail = Enum.ModelLevelOfDetail.SLIM
            end)
            sector.Parent = tileFolder
            spatialSectors[sectorKey] = sector
            spatialSectorCount += 1
        end
        clone.Parent = sector
        if useThreeDimensionalCollision then
            insertEnvironmentCollisionBoxes(
                candidateCollisionBoxes, collisionBuckets, largeCollisionBoxes,
                acceptedCollisionBoxes
            )
        end
        if clone:GetAttribute("RBLXTerrainRuntimeEcology") == true then
            CollectionService:AddTag(clone, "RBLXTerrainLiveEcology")
        end
        placed += 1
        environmentWriteCount += 1
        if placed % batchSize == 0 then
            setStatus(string.format(
                "Placing environment instances: %d/%d (%.1f%%)",
                placed, total, placed / total * 100
            ))
            task.wait()
        end
    end
    if not importCancelled then
        local counts = manifest.generation.counts or {}
        setStatus(string.format(
            "Placed %d ecosystem instances in %d stream sectors for %s (%d trees, %d rocks, %d ground plants, %d riparian plants, %d debris pieces, %d ice features); %d rejected by 3D model bounds.",
            placed, spatialSectorCount, tileName,
            counts.tree or 0, counts.rock or 0, counts.vegetation or 0,
            counts.riverbank or 0, counts.debris or 0, counts.ice or 0,
            rejectedByThreeDimensionalCollision
        ))
    end
end


local retainedEditableMeshes = {}
local retainedEditableImages = {}

local function createEditableImageFromTexture(texture, retain)
    local size = Vector2.new(texture.width, texture.height)
    local editableImage = AssetService:CreateEditableImage({Size = size})
    if not editableImage then
        error("Studio could not allocate an EditableImage. Check Studio EditableImage availability and reduce the number or resolution of texture atlases.")
    end
    local ok, err = pcall(function()
        editableImage:WritePixelsBuffer(Vector2.zero, size, buffer.fromstring(texture.bytes))
    end)
    if not ok then
        pcall(function() editableImage:Destroy() end)
        error("Editable terrain texture creation failed: " .. tostring(err))
    end
    if retain ~= false then
        table.insert(retainedEditableImages, editableImage)
    end
    return editableImage
end

local function createEditableMeshFromBinary(bytes)
    local editableMesh = nil
    local ok, result = pcall(function()
        editableMesh = AssetService:CreateEditableMesh()
        if not editableMesh then
            error("Studio could not allocate an EditableMesh. Check Studio EditableMesh availability and increase the collision voxel size or reduce chunk density.")
        end
        local data = buffer.fromstring(bytes)
        local binaryVersion = buffer.readu32(data, 8)
        local vertexStride = binaryVersion == 2 and 23 or 15
        local vertexCount = buffer.readu32(data, 12)
        local triangleCount = buffer.readu32(data, 16)
        local positions = table.create(vertexCount)
        local uvValues = binaryVersion == 2 and table.create(vertexCount) or nil
        local uniqueColors = {}
        local colorAlphas = {}
        local colorLookup = {}
        local vertexColorLookup = table.create(vertexCount)

        for index = 0, vertexCount - 1 do
            local offset = 20 + index * vertexStride
            positions[index + 1] = Vector3.new(
                buffer.readf32(data, offset),
                buffer.readf32(data, offset + 4),
                buffer.readf32(data, offset + 8)
            )
            if uvValues then
                uvValues[index + 1] = Vector2.new(
                    buffer.readf32(data, offset + 15),
                    buffer.readf32(data, offset + 19)
                )
            end
            local red = buffer.readu8(data, offset + 12)
            local green = buffer.readu8(data, offset + 13)
            local blue = buffer.readu8(data, offset + 14)
            local key = string.format("%d:%d:%d", red, green, blue)
            local colorIndex = colorLookup[key]
            if not colorIndex then
                colorIndex = #uniqueColors + 1
                colorLookup[key] = colorIndex
                uniqueColors[colorIndex] = Color3.fromRGB(red, green, blue)
                colorAlphas[colorIndex] = 1
            end
            vertexColorLookup[index + 1] = colorIndex
        end

        local vertexIds = editableMesh:BatchAdd(Enum.MeshAttribute.Vertex, positions)
        local colorIds = editableMesh:BatchAdd(Enum.MeshAttribute.Color, uniqueColors, colorAlphas)
        local uvIds = uvValues and editableMesh:BatchAdd(Enum.MeshAttribute.UV, uvValues) or nil
        local faces = table.create(triangleCount)
        local cornerVertexIds = table.create(triangleCount * 3)
        local cornerFaceIds = table.create(triangleCount * 3)
        local cornerColorIds = table.create(triangleCount * 3)
        local triangleOffset = 20 + vertexCount * vertexStride

        for index = 0, triangleCount - 1 do
            local offset = triangleOffset + index * 12
            local a = buffer.readu32(data, offset) + 1
            local b = buffer.readu32(data, offset + 4) + 1
            local c = buffer.readu32(data, offset + 8) + 1
            faces[index + 1] = {vertexIds[a], vertexIds[b], vertexIds[c]}
        end

        local faceIds = editableMesh:BatchAdd(Enum.MeshAttribute.Face, faces)
        local cornerIndex = 0
        for index = 1, triangleCount do
            local offset = triangleOffset + (index - 1) * 12
            local a = buffer.readu32(data, offset) + 1
            local b = buffer.readu32(data, offset + 4) + 1
            local c = buffer.readu32(data, offset + 8) + 1
            if uvIds then
                editableMesh:SetFaceUVs(faceIds[index], {uvIds[a], uvIds[b], uvIds[c]})
            end
            cornerIndex += 1
            cornerVertexIds[cornerIndex] = vertexIds[a]
            cornerFaceIds[cornerIndex] = faceIds[index]
            cornerColorIds[cornerIndex] = colorIds[vertexColorLookup[a]]
            cornerIndex += 1
            cornerVertexIds[cornerIndex] = vertexIds[b]
            cornerFaceIds[cornerIndex] = faceIds[index]
            cornerColorIds[cornerIndex] = colorIds[vertexColorLookup[b]]
            cornerIndex += 1
            cornerVertexIds[cornerIndex] = vertexIds[c]
            cornerFaceIds[cornerIndex] = faceIds[index]
            cornerColorIds[cornerIndex] = colorIds[vertexColorLookup[c]]
        end
        editableMesh:BatchSetVertexFaceAttributes(cornerVertexIds, cornerFaceIds, cornerColorIds)
        return editableMesh
    end)
    if not ok then
        if editableMesh then
            pcall(function() editableMesh:Destroy() end)
        end
        error("Editable terrain mesh creation failed. Details: " .. tostring(result))
    end
    return result
end

local function createMeshPartFromBinary(bytes, collisionFidelity, renderFidelity)
    local editableMesh = createEditableMeshFromBinary(bytes)
    local keepEditableMesh = false
    local ok, result = pcall(function()
        local meshContent = Content.fromObject(editableMesh)
        local baked = false
        local bakeOk, bakeResult, bakedContent = pcall(function()
            return AssetService:CreateDataModelContentAsync(meshContent)
        end)
        if bakeOk and bakeResult == Enum.CreateContentResult.Success then
            meshContent = bakedContent
            baked = true
        end
        local meshPart = AssetService:CreateMeshPartAsync(meshContent, {
            CollisionFidelity = collisionFidelity,
            RenderFidelity = renderFidelity,
        })
        if not baked then
            keepEditableMesh = true
            table.insert(retainedEditableMeshes, editableMesh)
        end
        return meshPart
    end)
    if not keepEditableMesh then
        pcall(function() editableMesh:Destroy() end)
    end
    if not ok then
        error("Editable terrain MeshPart creation failed. Check Studio mesh API availability and memory. For published experiences, enable Mesh / Image APIs in Experience Settings > Security and ensure the experience owner can access the assets. Details: " .. tostring(result))
    end
    return result
end

local function createMeshPartFromAsset(assetId, collisionFidelity, renderFidelity)
    local numericId = tonumber(assetId)
    if not meshIsFinite(numericId) or numericId <= 0 or numericId % 1 ~= 0 then
        error("Persistent mesh asset registry contains an invalid asset ID.")
    end
    return AssetService:CreateMeshPartAsync(Content.fromAssetId(numericId), {
        CollisionFidelity = collisionFidelity,
        RenderFidelity = renderFidelity,
    })
end

local function meshAssetPackageFolder(data, create)
    local root = ReplicatedStorage:FindFirstChild("RBLXTerrainMeshAssets")
    if root and (not root:IsA("Folder") or root:GetAttribute("RBLXTerrainGenerated") ~= true) then
        error("ReplicatedStorage.RBLXTerrainMeshAssets exists but is not an RBLX Terrain registry folder; it was left untouched.")
    end
    if not root and create then
        root = Instance.new("Folder")
        root.Name = "RBLXTerrainMeshAssets"
        root:SetAttribute("RBLXTerrainGenerated", true)
        root.Parent = ReplicatedStorage
        meshWriteCount += 1
    end
    if not root then return nil end
    local package = root:FindFirstChild(data.package_name)
    if package and (not package:IsA("Folder") or package:GetAttribute("RBLXTerrainGenerated") ~= true) then
        error("The persistent mesh asset registry contains an unmarked package entry; it was left untouched.")
    end
    if not package and create then
        package = Instance.new("Folder")
        package.Name = data.package_name
        package:SetAttribute("RBLXTerrainGenerated", true)
        package.Parent = root
        meshWriteCount += 1
    end
    return package
end

local function meshAssetRegistryId(data, key)
    local package = meshAssetPackageFolder(data, false)
    local entry = package and package:FindFirstChild(key)
    if entry and (not entry:IsA("StringValue") or entry:GetAttribute("RBLXTerrainGenerated") ~= true) then
        error("Persistent mesh asset registry entry " .. key .. " is not a marked RBLX Terrain StringValue; it was left untouched.")
    end
    return entry and entry.Value or nil
end

local function storeMeshAssetRegistryId(data, key, assetId, version)
    local package = meshAssetPackageFolder(data, true)
    local entry = package:FindFirstChild(key)
    if not entry then
        entry = Instance.new("StringValue")
        entry.Name = key
        entry:SetAttribute("RBLXTerrainGenerated", true)
        entry.Parent = package
        meshWriteCount += 1
    elseif not entry:IsA("StringValue") or entry:GetAttribute("RBLXTerrainGenerated") ~= true then
        error("Persistent mesh asset registry entry " .. key .. " is not a marked RBLX Terrain StringValue; it was left untouched.")
    end
    entry.Value = tostring(assetId)
    entry:SetAttribute("LastPublishedVersion", tostring(version or ""))
    entry:SetAttribute("PackageSource", data.manifest.source_name)
    meshWriteCount += 1
end

local function meshAssetKey(chunkId, kind, tier)
    if kind == "Texture" then
        return string.format("Chunk_%04d_Texture", chunkId)
    end
    if kind == "LOD" then
        return string.format("Chunk_%04d_LOD%d", chunkId, tier)
    end
    if kind == "Normal" or kind == "Roughness" or kind == "Metalness" then
        return string.format("Chunk_%04d_%s", chunkId, kind)
    end
    return string.format("Chunk_%04d_Collision_%03d", chunkId, tier)
end

local function publishMeshPackage(data)
    local prefix = string.gsub(assetNameInput.Text, "^%s*(.-)%s*$", "%1")
    if prefix == "" then
        error("Enter a non-empty mesh asset name prefix.")
    end
    local creatorTypeText = string.lower(string.gsub(assetCreatorTypeInput.Text, "%s+", ""))
    local creatorType = creatorTypeText == "group" and Enum.AssetCreatorType.Group
        or creatorTypeText == "user" and Enum.AssetCreatorType.User
        or nil
    if not creatorType then
        error("Asset creator type must be User or Group.")
    end
    local creatorIdText = string.gsub(assetCreatorIdInput.Text, "%s+", "")
    local creatorId = nil
    if creatorIdText ~= "" then
        creatorId = tonumber(creatorIdText)
        if not creatorId or creatorId <= 0 or creatorId % 1 ~= 0 then
            error("Creator ID must be a positive whole number.")
        end
    elseif creatorType == Enum.AssetCreatorType.Group then
        error("A Group creator requires an explicit group ID.")
    end

    local successResult = Enum.CreateAssetResult.Success
    local published, updated = 0, 0

    local function stopIfCancelled()
        if not cancelRequested then return false end
        setStatus(string.format(
            "Mesh asset publishing cancelled after %d new asset(s) and %d version update(s). Uploaded assets remain in the creator inventory; saved registry entries can be used for the next run.",
            published, updated
        ))
        return true
    end

    local function publishFailure(action, key, failure)
        local code = type(failure) == "table" and tostring(failure.Code or "") or ""
        local reason = type(failure) == "table" and tostring(failure.Reason or "") or ""
        if code == "NotAllowed" and reason == "Prompted" then
            return action .. " for " .. key ..
                " requested Studio asset-upload permission. Allow the permission prompt, then click Publish/update again."
        elseif code == "NotAllowed" then
            return action .. " for " .. key ..
                " was denied. For a local plugin, enable File > Studio Settings > Advanced > Allow Local Plugins To Create Assets. For a Creator Store plugin, enable Asset Creation in Plugins > Manage Plugins."
        elseif code == "PermissionDenied" then
            return action .. " for " .. key ..
                " was denied because the selected user/group cannot create or edit this asset. Check the creator ID, group role and existing asset ownership."
        elseif code == "RateLimited" then
            local retryAfter = type(failure) == "table" and tonumber(failure.RetryAfter) or nil
            return action .. " for " .. key ..
                " was rate-limited" .. (retryAfter and ("; retry after " .. tostring(retryAfter) .. " seconds") or "") .. "."
        end
        return action .. " failed for " .. key .. ": " .. tostring(failure) ..
            ". Check Studio asset-creation permission, the selected creator's rights and Roblox asset moderation."
    end

    local function publishEditableAsset(object, assetType, key, assetName, description)
        local existingId = meshAssetRegistryId(data, key)
        local existingNumericId = existingId and tonumber(existingId) or nil
        if existingId and (
            not meshIsFinite(existingNumericId) or existingNumericId <= 0
            or existingNumericId % 1 ~= 0
        ) then
            error("Persistent asset registry contains an invalid ID for " .. key .. "; the value was not overwritten.")
        end

        local assetId, version
        if existingId then
            -- Mesh/Image UpdateTarget versioning is not available yet. Keep the
            -- supported version API for existing asset IDs, while new assets
            -- use the Content-returning platform API.
            local requestParameters = {CreatorType = creatorType}
            if creatorId then requestParameters.CreatorId = creatorId end
            local ok, result, value = pcall(function()
                return AssetService:CreateAssetVersionAsync(
                    object, assetType, existingNumericId, requestParameters
                )
            end)
            if not ok then
                error(publishFailure("Asset version update", key, result))
            end
            if result ~= successResult then
                error("Roblox rejected the asset version update for " .. key ..
                    ": " .. tostring(result) .. " / " .. tostring(value))
            end
            assetId = existingNumericId
            version = tonumber(value)
            updated += 1
        else
            local options = {
                Name = string.sub(assetName, 1, 50),
                Description = description,
                CreatorType = creatorType,
            }
            if creatorId then options.CreatorId = creatorId end
            local ok, content = pcall(function()
                return AssetService:CreatePlatformContentAsync(object, assetType, options)
            end)
            if not ok then
                error(publishFailure("Asset publish", key, content))
            end
            local uriOk, uri = pcall(function()
                return content.Uri
            end)
            local idText, versionText
            if uriOk and type(uri) == "string" then
                idText, versionText = string.match(
                    uri, "^rbxassetid://(%d+)&version=(%d+)$"
                )
            end
            assetId = tonumber(idText)
            version = tonumber(versionText)
            if not assetId or not version then
                error("Roblox published " .. key ..
                    " but returned an unrecognized Content URI. The asset may exist; inspect Asset Manager before retrying.")
            end
            published += 1
        end

        storeMeshAssetRegistryId(data, key, assetId, version or 1)
    end

    local function publishOne(bytes, key, assetName)
        local editableMesh = createEditableMeshFromBinary(bytes)
        local ok, err = pcall(function()
            publishEditableAsset(
                editableMesh, Enum.AssetType.Mesh, key, assetName,
                "Generated by RBLX Terrain Studio for " .. data.manifest.source_name
            )
        end)
        pcall(function() editableMesh:Destroy() end)
        if not ok then
            error(tostring(err))
        end
    end

    local function publishImage(texture, key, assetName, description)
        local editableImage = createEditableImageFromTexture(texture, false)
        local ok, err = pcall(function()
            publishEditableAsset(
                editableImage, Enum.AssetType.Image, key, assetName, description
            )
        end)
        pcall(function() editableImage:Destroy() end)
        if not ok then
            error(tostring(err))
        end
    end

    for _, chunk in ipairs(data.manifest.chunks) do
        for tier = 0, (data.manifest.lod.enabled and 2 or 0) do
            if stopIfCancelled() then return false end
            local entry = chunk.lods[tostring(tier)]
            local key = meshAssetKey(chunk.id, "LOD", tier)
            publishOne(data.binaries[entry.file].bytes, key,
                string.format("%s %s Chunk %04d LOD %d", prefix, data.manifest.source_name, chunk.id, tier))
            task.wait()
        end
        local texture = data.textures[chunk.id]
        if texture then
            if stopIfCancelled() then return false end
            publishImage(
                texture, meshAssetKey(chunk.id, "Texture", 0),
                string.format("%s %s Chunk %04d Color", prefix, data.manifest.source_name, chunk.id),
                "Generated terrain color atlas for " .. data.manifest.source_name
            )
            task.wait()
        end
        local pbrMaps = data.pbr_textures[chunk.id]
        if pbrMaps then
            for _, mapName in ipairs({"normal", "roughness", "metalness"}) do
                if stopIfCancelled() then return false end
                local registryType = string.upper(string.sub(mapName, 1, 1)) .. string.sub(mapName, 2)
                publishImage(
                    pbrMaps[mapName],
                    meshAssetKey(chunk.id, registryType, 0),
                    string.format("%s %s Chunk %04d %s", prefix, data.manifest.source_name, chunk.id, registryType),
                    "Generated terrain " .. mapName .. " PBR map for " .. data.manifest.source_name
                )
                task.wait()
            end
        end
        if data.manifest.collision.enabled then
            local pieces = data.manifest.format_version >= 2
                and chunk.collision.pieces
                or {chunk.collision}
            for pieceIndex, piece in ipairs(pieces) do
                if stopIfCancelled() then return false end
                local key = meshAssetKey(chunk.id, "Collision", piece.piece_index or (pieceIndex - 1))
                publishOne(data.binaries[piece.file].bytes, key,
                    string.format("%s %s Chunk %04d Collision %03d", prefix, data.manifest.source_name, chunk.id, piece.piece_index or (pieceIndex - 1)))
                task.wait()
            end
        end
    end
    setStatus(string.format(
        "Mesh assets published: %d new, %d updated. Asset IDs are stored in ReplicatedStorage/RBLXTerrainMeshAssets/%s; save the place to retain the registry.",
        published, updated, data.package_name
    ))
end

local CLIENT_LOD_CONTROLLER_SOURCE = [==[
local CollectionService = game:GetService("CollectionService")
local AssetService = game:GetService("AssetService")
local TAG = "RBLXTerrainMeshLODGroup"
local states = {}

local function setVisibleTier(state, tier)
    for index, part in ipairs(state.parts) do
        if part and part.Parent then
            part.LocalTransparencyModifier = ((index - 1) == tier) and 0 or 1
        end
    end
    state.tier = tier
end

local function destroyPbrImages(state)
    if not state.pbrImages then return end
    for _, editableImage in pairs(state.pbrImages) do
        pcall(function() editableImage:Destroy() end)
    end
    state.pbrImages = nil
end

local function loadPbrImages(state)
    if state.pbrImages then return state.pbrImages end
    local imageAssets = {
        color = state.textureAssetId,
        normal = state.pbrAssetIds.normal,
        roughness = state.pbrAssetIds.roughness,
        metalness = state.pbrAssetIds.metalness,
    }
    local images = {}
    for mapName, assetId in pairs(imageAssets) do
        local ok, editableImage = pcall(function()
            return AssetService:CreateEditableImageAsync(Content.fromAssetId(assetId))
        end)
        if not ok or not editableImage then
            for _, createdImage in pairs(images) do
                pcall(function() createdImage:Destroy() end)
            end
            error("Could not load the published " .. mapName .. " image asset " ..
                tostring(assetId) .. ": " .. tostring(editableImage))
        end
        images[mapName] = editableImage
    end
    state.pbrImages = images
    return images
end

local function applyStateAppearance(part, state)
    if state.pbrAssetIds and state.textureAssetId and not state.pbrLoadFailed then
        local appearance = nil
        -- Newer Studio builds can opt into mixed Content/asset-ID maps. Try
        -- that efficient path first, then fall back to the stable EditableImage
        -- contract so the controller does not require a Studio beta feature.
        if state.pbrAssetAppearanceSupported ~= false then
            local directOk, directAppearance = pcall(function()
                return AssetService:CreateSurfaceAppearanceAsync({
                    ColorMap = Content.fromAssetId(state.textureAssetId),
                    NormalMap = Content.fromAssetId(state.pbrAssetIds.normal),
                    RoughnessMap = Content.fromAssetId(state.pbrAssetIds.roughness),
                    MetalnessMap = Content.fromAssetId(state.pbrAssetIds.metalness),
                })
            end)
            if directOk and directAppearance then
                state.pbrAssetAppearanceSupported = true
                appearance = directAppearance
            else
                state.pbrAssetAppearanceSupported = false
            end
        end
        if not appearance then
            local editableOk, editableAppearance = pcall(function()
                local images = loadPbrImages(state)
                return AssetService:CreateSurfaceAppearanceAsync({
                    ColorMap = Content.fromObject(images.color),
                    NormalMap = Content.fromObject(images.normal),
                    RoughnessMap = Content.fromObject(images.roughness),
                    MetalnessMap = Content.fromObject(images.metalness),
                })
            end)
            if editableOk then
                appearance = editableAppearance
            else
                state.pbrLoadFailed = true
                warn("RBLX Terrain PBR images could not be loaded; using the color atlas. " .. tostring(editableAppearance))
            end
        end
        if appearance then
            appearance.Name = "RBLXTerrainPBR"
            appearance.Parent = part
            return
        end
    end
    if state.textureAssetId then
        part.TextureContent = Content.fromAssetId(state.textureAssetId)
    end
end

local function setLazyTier(state, tier)
    if state.tier == tier then return end
    local assetId = state.assetIds[tier]
    if not assetId then return end
    local ok, newPart = pcall(function()
        return AssetService:CreateMeshPartAsync(Content.fromAssetId(assetId), {
            CollisionFidelity = Enum.CollisionFidelity.Box,
            RenderFidelity = state.renderFidelity,
        })
    end)
    if not ok or not newPart then
        warn("RBLX Terrain LOD asset could not be loaded; retaining the current detail level. " .. tostring(newPart))
        return
    end
    newPart.Name = "RenderLOD" .. tostring(tier)
    newPart.Anchored = true
    newPart.CanCollide = false
    newPart.CanTouch = false
    newPart.CanQuery = state.canQuery
    newPart.CastShadow = state.castShadow
    newPart.CFrame = state.cframe
    applyStateAppearance(newPart, state)
    newPart:SetAttribute("RBLXTerrainGenerated", true)
    newPart:SetAttribute("RBLXTerrainLODTier", tier)
    newPart.Parent = state.model
    local previous = state.currentPart
    state.currentPart = newPart
    state.tier = tier
    if previous and previous ~= newPart and previous.Parent then
        previous:Destroy()
    end
end

local function setTier(state, tier)
    if state.lazy then
        setLazyTier(state, tier)
    else
        setVisibleTier(state, tier)
    end
end

local function attach(model)
    if states[model] then return end
    local lazy = model:GetAttribute("RBLXTerrainMeshLazyLOD") == true
    local firstPart = model:WaitForChild("RenderLOD0", 30)
    if not model.Parent or not firstPart then return end
    local parts = nil
    if not lazy then
        parts = {
            firstPart,
            model:WaitForChild("RenderLOD1", 30),
            model:WaitForChild("RenderLOD2", 30),
        }
        if not parts[2] or not parts[3] then return end
    end
    local center = model:GetAttribute("RBLXTerrainLODCenter")
    if typeof(center) ~= "Vector3" then return end
    local state = {
        model = model,
        lazy = lazy,
        parts = parts,
        currentPart = firstPart,
        cframe = firstPart.CFrame,
        castShadow = firstPart.CastShadow,
        canQuery = model:GetAttribute("RBLXTerrainLODCanQuery") == true,
        renderFidelity = firstPart.RenderFidelity,
        textureAssetId = tonumber(model:GetAttribute("RBLXTerrainLODTextureAsset")),
        pbrAssetIds = {
            normal = tonumber(model:GetAttribute("RBLXTerrainLODNormalAsset")),
            roughness = tonumber(model:GetAttribute("RBLXTerrainLODRoughnessAsset")),
            metalness = tonumber(model:GetAttribute("RBLXTerrainLODMetalnessAsset")),
        },
        assetIds = {
            [0] = tonumber(model:GetAttribute("RBLXTerrainLODAsset0")),
            [1] = tonumber(model:GetAttribute("RBLXTerrainLODAsset1")),
            [2] = tonumber(model:GetAttribute("RBLXTerrainLODAsset2")),
        },
        center = center,
        radius = math.max(0, tonumber(model:GetAttribute("RBLXTerrainLODBoundsRadius")) or 0),
        medium = tonumber(model:GetAttribute("RBLXTerrainLODMidDistance")) or 600,
        low = tonumber(model:GetAttribute("RBLXTerrainLODLowDistance")) or 1600,
        hysteresis = math.max(0, tonumber(model:GetAttribute("RBLXTerrainLODHysteresis")) or 100),
        tier = -1,
    }
    if state.pbrAssetIds.normal == nil or state.pbrAssetIds.roughness == nil or
        state.pbrAssetIds.metalness == nil then
        state.pbrAssetIds = nil
    end
    if lazy and (
        not state.assetIds[0] or not state.assetIds[1] or not state.assetIds[2] or
        (model:GetAttribute("RBLXTerrainLODHasPBR") == true and not state.pbrAssetIds)
    ) then
        state.lazy = false
        state.parts = {
            firstPart,
            model:WaitForChild("RenderLOD1", 30),
            model:WaitForChild("RenderLOD2", 30),
        }
        if not state.parts[2] or not state.parts[3] then return end
    end
    states[model] = state
    if state.lazy then
        state.tier = 0
    else
        setVisibleTier(state, 0)
    end
end

local function detach(model)
    local state = states[model]
    if state then
        destroyPbrImages(state)
        states[model] = nil
    end
end

for _, model in ipairs(CollectionService:GetTagged(TAG)) do
    task.spawn(attach, model)
end
CollectionService:GetInstanceAddedSignal(TAG):Connect(function(model)
    task.spawn(attach, model)
end)
CollectionService:GetInstanceRemovedSignal(TAG):Connect(detach)

while true do
    local camera = workspace.CurrentCamera
    if camera then
        local cameraPosition = camera.CFrame.Position
        for model, state in pairs(states) do
            if not model.Parent then
                destroyPbrImages(state)
                states[model] = nil
            else
                local distance = math.max(0, (cameraPosition - state.center).Magnitude - state.radius)
                local tier = state.tier
                if tier == 0 then
                    if distance > state.low + state.hysteresis then
                        tier = 2
                    elseif distance > state.medium + state.hysteresis then
                        tier = 1
                    end
                elseif tier == 1 then
                    if distance < state.medium - state.hysteresis then
                        tier = 0
                    elseif distance > state.low + state.hysteresis then
                        tier = 2
                    end
                elseif tier == 2 then
                    if distance < state.medium - state.hysteresis then
                        tier = 0
                    elseif distance < state.low - state.hysteresis then
                        tier = 1
                    end
                end
                if tier ~= state.tier then
                    setTier(state, tier)
                end
            end
        end
    end
    task.wait(0.2)
end
]==]

local function ensureClientLodController()
    local scripts = StarterPlayer:FindFirstChildOfClass("StarterPlayerScripts")
    if not scripts then
        error("StarterPlayer has no StarterPlayerScripts container. Add StarterPlayerScripts under StarterPlayer in Explorer and retry mesh placement.")
    end
    local existing = scripts:FindFirstChild("RBLXTerrainMeshLODController")
    if existing and (
        not existing:IsA("LocalScript") or
        existing:GetAttribute("RBLXTerrainGenerated") ~= true
    ) then
        error("StarterPlayerScripts.RBLXTerrainMeshLODController already exists and is not managed by RBLX Terrain.")
    end
    local controller = existing
    if not controller then
        controller = Instance.new("LocalScript")
        controller.Name = "RBLXTerrainMeshLODController"
        controller:SetAttribute("RBLXTerrainGenerated", true)
        controller.Parent = scripts
        meshWriteCount += 1
    end
    controller.Source = CLIENT_LOD_CONTROLLER_SOURCE
    return controller
end

local function meshPackageCFrame(origin)
    return CFrame.new(origin[1], origin[2], origin[3])
end

local function applyPackageAppearance(part, colorAssetId, pbrAssetIds, localTextureImage)
    if pbrAssetIds and colorAssetId then
        local appearance = Instance.new("SurfaceAppearance")
        local ok, failure = pcall(function()
            -- Studio plugins can write these PluginSecurity Content properties.
            -- This creates a place-persistent reference to the published maps.
            appearance.ColorMapContent = Content.fromAssetId(colorAssetId)
            appearance.NormalMapContent = Content.fromAssetId(pbrAssetIds.normal)
            appearance.RoughnessMapContent = Content.fromAssetId(pbrAssetIds.roughness)
            appearance.MetalnessMapContent = Content.fromAssetId(pbrAssetIds.metalness)
        end)
        if ok then
            appearance.Name = "RBLXTerrainPBR"
            appearance.Parent = part
            return true
        end
        pcall(function() appearance:Destroy() end)
        setStatus("PBR content properties could not be assigned; using the color atlas. " .. tostring(failure))
    end
    if colorAssetId then
        part.TextureContent = Content.fromAssetId(colorAssetId)
        return false
    end
    if localTextureImage then
        part.TextureContent = Content.fromObject(localTextureImage)
    end
    return false
end

local function placeMeshPackage(data)
    local manifest = data.manifest
    local isDynamicPackage = manifest.format_version >= 2 and manifest.lod.enabled
    local requestedTier = tonumber(meshLodInput.Text)
    if manifest.format_version == 1 and (
        not requestedTier or requestedTier % 1 ~= 0 or requestedTier < 0 or requestedTier > 2
    ) then
        error("Legacy mesh LOD tier must be 0, 1 or 2.")
    end
    if manifest.format_version == 1 and not manifest.lod.enabled and requestedTier ~= 0 then
        error("This package only contains LOD tier 0; enable mesh LOD and re-export to use tiers 1 and 2.")
    end
    local collisionText = string.lower(string.gsub(meshCollisionInput.Text, "%s+", ""))
    if collisionText ~= "true" and collisionText ~= "false" then
        error("Collision proxy setting must be true or false.")
    end
    local useCollision = manifest.collision.enabled and collisionText == "true"
    local batchSize = tonumber(meshBatchInput.Text)
    if not batchSize or batchSize % 1 ~= 0 or batchSize < 1 or batchSize > 8 then
        error("Mesh chunk batch size must be an integer from 1 to 8.")
    end
    local requestedCollision = string.upper(string.gsub(meshCollisionFidelityInput.Text, "[^%w]", ""))
    local collisionFidelityByName = {
        BOX = Enum.CollisionFidelity.Box,
        HULL = Enum.CollisionFidelity.Hull,
        DEFAULT = Enum.CollisionFidelity.Default,
        PRECISECONVEXDECOMPOSITION = Enum.CollisionFidelity.PreciseConvexDecomposition,
        TUNABLE = Enum.CollisionFidelity.Tunable,
    }
    local collisionFidelity = collisionFidelityByName[requestedCollision]
    if not collisionFidelity then
        error("Collision fidelity must be Box, Hull, Default or PreciseConvexDecomposition.")
    end

    local function hasRegisteredMeshAsset(key)
        local numericId = tonumber(meshAssetRegistryId(data, key))
        return numericId ~= nil and numericId > 0 and numericId % 1 == 0
    end
    local hasAssetBackedLodChunk = false
    if isDynamicPackage then
        for _, candidate in ipairs(manifest.chunks) do
            local complete = true
            for tier = 0, 2 do
                if not hasRegisteredMeshAsset(meshAssetKey(candidate.id, "LOD", tier)) then
                    complete = false
                    break
                end
            end
            if complete and data.textures[candidate.id] then
                complete = hasRegisteredMeshAsset(
                    meshAssetKey(candidate.id, "Texture", 0)
                )
            end
            if complete then
                hasAssetBackedLodChunk = true
                break
            end
        end
    end
    if hasAssetBackedLodChunk then
        -- Validate/install the controller before modifying Workspace. Chunks
        -- without complete persistent assets use one native-Automatic mesh and
        -- do not need a camera-distance controller.
        ensureClientLodController()
    end
    local rootFolder = workspace:FindFirstChild("RBLX_TerrainMeshes")
    if rootFolder and not rootFolder:IsA("Folder") then
        error("Workspace.RBLX_TerrainMeshes exists but is not a Folder.")
    end
    local packageFolder = rootFolder and rootFolder:FindFirstChild(data.package_name)
    if packageFolder and (
        not packageFolder:IsA("Folder") or
        packageFolder:GetAttribute("RBLXTerrainGenerated") ~= true
    ) then
        error("Workspace.RBLX_TerrainMeshes/" .. data.package_name ..
            " already exists and is not an RBLX Terrain generated folder. Rename it before importing.")
    end
    if not rootFolder then
        rootFolder = Instance.new("Folder")
        rootFolder.Name = "RBLX_TerrainMeshes"
        rootFolder:SetAttribute("RBLXTerrainGenerated", true)
        rootFolder.Parent = workspace
        meshWriteCount += 1
    end
    if packageFolder then
        packageFolder:Destroy()
        meshWriteCount += 1
    end
    packageFolder = Instance.new("Folder")
    packageFolder.Name = data.package_name
    packageFolder:SetAttribute("RBLXTerrainGenerated", true)
    packageFolder:SetAttribute("RBLXTerrainMeshPackageVersion", manifest.format_version)
    packageFolder:SetAttribute("RBLXTerrainSourceName", manifest.source_name)
    packageFolder:SetAttribute("RBLXTerrainLODEnabled", manifest.lod.enabled)
    packageFolder:SetAttribute("RBLXTerrainDynamicLOD", isDynamicPackage)
    packageFolder:SetAttribute("RBLXTerrainCollisionEnabled", useCollision)
    packageFolder.Parent = rootFolder
    meshWriteCount += 1

    local renderFidelity = manifest.render.fidelity == "AUTOMATIC"
        and Enum.RenderFidelity.Automatic
        or Enum.RenderFidelity.Performance
    local placedChunks = 0
    local reportedSingleTierFallback = false

    local function createPackagePart(binaryEntry, assetKey, fidelity, partRenderFidelity)
        local assetId = meshAssetRegistryId(data, assetKey)
        if assetId then
            local ok, part = pcall(createMeshPartFromAsset, assetId, fidelity, partRenderFidelity)
            if ok then
                return part, "asset"
            end
            setStatus("Persistent asset " .. assetKey .. " could not be loaded; using the package binary. " .. tostring(part))
        end
        return createMeshPartFromBinary(data.binaries[binaryEntry.file].bytes, fidelity, partRenderFidelity), "binary"
    end

    for _, chunk in ipairs(manifest.chunks) do
        if cancelRequested then
            importCancelled = true
            setStatus(string.format(
                "Mesh placement cancelled after %d/%d chunks. One Studio Undo reverts this package.",
                placedChunks, #manifest.chunks
            ))
            break
        end
        local chunkModel = Instance.new("Model")
        chunkModel.Name = string.format("Chunk_%04d", chunk.id)
        chunkModel:SetAttribute("RBLXTerrainGenerated", true)
        chunkModel:SetAttribute("RBLXTerrainChunkId", chunk.id)
        pcall(function()
            -- Stream render tiers and collision proxies as one unit.
            chunkModel.ModelStreamingMode = Enum.ModelStreamingMode.Atomic
        end)
        chunkModel.Parent = packageFolder
        meshWriteCount += 1

        local tiers = {}
        local lazyAssetLod = isDynamicPackage
        local renderAssetIds = {}
        local textureAssetId = nil
        if data.textures[chunk.id] then
            local registeredTexture = meshAssetRegistryId(data, meshAssetKey(chunk.id, "Texture", 0))
            textureAssetId = tonumber(registeredTexture)
            if not textureAssetId or textureAssetId <= 0 or textureAssetId % 1 ~= 0 then
                textureAssetId = nil
            end
        end
        local pbrAssetIds = nil
        local pbrTextures = data.pbr_textures[chunk.id]
        if pbrTextures and textureAssetId then
            local candidateIds = {}
            local allMapsPublished = true
            for _, mapName in ipairs({"normal", "roughness", "metalness"}) do
                local registryType = string.upper(string.sub(mapName, 1, 1)) .. string.sub(mapName, 2)
                local id = tonumber(meshAssetRegistryId(data, meshAssetKey(chunk.id, registryType, 0)))
                if not id or id <= 0 or id % 1 ~= 0 then
                    allMapsPublished = false
                    break
                end
                candidateIds[mapName] = id
            end
            if allMapsPublished then
                pbrAssetIds = candidateIds
            end
        end
        if lazyAssetLod then
            for tier = 0, 2 do
                local assetId = meshAssetRegistryId(data, meshAssetKey(chunk.id, "LOD", tier))
                local numericId = tonumber(assetId)
                if not numericId or numericId <= 0 or numericId % 1 ~= 0 then
                    lazyAssetLod = false
                    break
                end
                renderAssetIds[tier] = numericId
            end
            if lazyAssetLod and data.textures[chunk.id] and not textureAssetId then
                lazyAssetLod = false
            end
            -- PBR images are optional enhancements, not a prerequisite for
            -- asset-backed geometry LOD. The client applies SurfaceAppearance
            -- only when all three maps are registered; otherwise it keeps the
            -- published albedo atlas and still loads exactly one render tier.
        end
        if isDynamicPackage and lazyAssetLod then
            tiers = {0}
            local switching = manifest.lod.distance_switching
            local bounds = chunk.bounds
            local center = Vector3.new(
                (bounds[1] + bounds[4]) * 0.5,
                (bounds[2] + bounds[5]) * 0.5,
                (bounds[3] + bounds[6]) * 0.5
            )
            local radius = (Vector3.new(
                bounds[4] - bounds[1],
                bounds[5] - bounds[2],
                bounds[6] - bounds[3]
            ) * 0.5).Magnitude
            chunkModel:SetAttribute("RBLXTerrainLODCenter", center)
            chunkModel:SetAttribute("RBLXTerrainLODBoundsRadius", radius)
            chunkModel:SetAttribute("RBLXTerrainLODMidDistance", tonumber(switching.medium_distance_studs))
            chunkModel:SetAttribute("RBLXTerrainLODLowDistance", tonumber(switching.low_distance_studs))
            chunkModel:SetAttribute("RBLXTerrainLODHysteresis", tonumber(switching.hysteresis_studs))
            chunkModel:SetAttribute("RBLXTerrainMeshLazyLOD", true)
            chunkModel:SetAttribute("RBLXTerrainLODCanQuery", not useCollision)
            if textureAssetId then
                chunkModel:SetAttribute("RBLXTerrainLODTextureAsset", textureAssetId)
            end
            if pbrAssetIds then
                chunkModel:SetAttribute("RBLXTerrainLODHasPBR", true)
                chunkModel:SetAttribute("RBLXTerrainLODNormalAsset", pbrAssetIds.normal)
                chunkModel:SetAttribute("RBLXTerrainLODRoughnessAsset", pbrAssetIds.roughness)
                chunkModel:SetAttribute("RBLXTerrainLODMetalnessAsset", pbrAssetIds.metalness)
            end
            chunkModel:SetAttribute("RBLXTerrainLODAsset0", renderAssetIds[0])
            chunkModel:SetAttribute("RBLXTerrainLODAsset1", renderAssetIds[1])
            chunkModel:SetAttribute("RBLXTerrainLODAsset2", renderAssetIds[2])
            CollectionService:AddTag(chunkModel, "RBLXTerrainMeshLODGroup")
        elseif isDynamicPackage then
            -- Without the complete persistent render-asset registry, the three
            -- binary tiers cannot be loaded on demand. Keep only the high-detail
            -- mesh resident and let Roblox generate its native Automatic LOD.
            tiers = {0}
            chunkModel:SetAttribute("RBLXTerrainMeshLazyLOD", false)
            chunkModel:SetAttribute("RBLXTerrainMeshSingleTierFallback", true)
            if not reportedSingleTierFallback then
                setStatus(
                    "Some chunks have no complete persistent LOD asset registry. Using one high-detail mesh with Roblox Automatic render fidelity to avoid keeping three meshes resident."
                )
                reportedSingleTierFallback = true
            end
        elseif manifest.lod.enabled then
            tiers = {requestedTier}
        else
            tiers = {0}
        end

        local localTextureImage = nil
        if data.textures[chunk.id] and not textureAssetId then
            localTextureImage = createEditableImageFromTexture(data.textures[chunk.id])
        end
        for _, tier in ipairs(tiers) do
            local lodEntry = chunk.lods[tostring(tier)]
            local partName = isDynamicPackage and ("RenderLOD" .. tostring(tier)) or
                (manifest.format_version == 1 and "RenderMesh" or "RenderLOD0")
            local key = meshAssetKey(chunk.id, "LOD", tier)
            local partRenderFidelity = (
                isDynamicPackage and not lazyAssetLod
            ) and Enum.RenderFidelity.Automatic or renderFidelity
            local renderPart = createPackagePart(
                lodEntry, key, Enum.CollisionFidelity.Box, partRenderFidelity
            )
            renderPart.Name = partName
            renderPart.Anchored = true
            renderPart.CanCollide = false
            renderPart.CanTouch = false
            renderPart.CanQuery = not useCollision
            renderPart.CastShadow = manifest.render.cast_shadows
            local water = chunk.water
            if type(water) == "table" then
                local isWater = water.is_water ~= false
                local materialName = tostring(water.material or (isWater and "Glass" or "Grass"))
                local material = Enum.Material[materialName]
                if material then
                    renderPart.Material = material
                end
                local transparency = tonumber(water.transparency)
                local reflectance = tonumber(water.reflectance)
                if meshIsFinite(transparency) then
                    renderPart.Transparency = math.clamp(transparency, 0, 0.8)
                end
                if meshIsFinite(reflectance) then
                    renderPart.Reflectance = math.clamp(reflectance, 0, 1)
                end
                renderPart.CanCollide = water.can_collide == true
                renderPart.CanQuery = water.can_collide == true
                renderPart.CastShadow = water.cast_shadows == true
                renderPart:SetAttribute("RBLXTerrainWater", isWater)
                renderPart:SetAttribute("RBLXTerrainWaterKind", tostring(water.kind or "WATER"))
                renderPart:SetAttribute("RBLXTerrainWaterBasinId", tonumber(water.basin_id) or 0)
                renderPart:SetAttribute("RBLXTerrainWaterStreamOrder", tonumber(water.stream_order) or 0)
                renderPart:SetAttribute("RBLXTerrainWaterReachId", tostring(water.reach_id or ""))
                renderPart:SetAttribute("RBLXTerrainWaterSourceLake", tostring(water.source_lake or ""))
                renderPart:SetAttribute("RBLXTerrainWaterfallDropStuds", tonumber(water.drop_studs) or 0)
            end
            renderPart.CFrame = meshPackageCFrame(chunk.origin)
            local texture = data.textures[chunk.id]
            if texture then
                applyPackageAppearance(renderPart, textureAssetId, pbrAssetIds, localTextureImage)
            end
            renderPart:SetAttribute("RBLXTerrainGenerated", true)
            renderPart:SetAttribute("RBLXTerrainChunkId", chunk.id)
            renderPart:SetAttribute("RBLXTerrainLODTier", tier)
            renderPart.Parent = chunkModel
            meshWriteCount += 1
        end

        if useCollision and chunk.collision then
            local collisionPieces
            if manifest.format_version >= 2 then
                collisionPieces = chunk.collision.pieces
            else
                collisionPieces = {chunk.collision}
            end
            for pieceIndex, piece in ipairs(collisionPieces) do
                local stableIndex = piece.piece_index or (pieceIndex - 1)
                local key = meshAssetKey(chunk.id, "Collision", stableIndex)
                local collisionPart = createPackagePart(
                    piece, key, collisionFidelity, Enum.RenderFidelity.Performance
                )
                collisionPart.Name = string.format("CollisionProxy_%03d", stableIndex)
                if requestedCollision == "TUNABLE" then
                    local precision = tonumber(manifest.collision.precision) or 0.78 or 0.78
                    local precisionOk, precisionFailure = pcall(function()
                        collisionPart.CollisionPrecision = precision
                    end)
                    if not precisionOk then
                        error(
                            "Roblox Tunable collision precision could not be applied to "
                            .. collisionPart.Name .. ": " .. tostring(precisionFailure)
                        )
                    end
                end
                collisionPart.Anchored = true
                collisionPart.CanCollide = true
                collisionPart.CanTouch = false
                collisionPart.CanQuery = true
                collisionPart.Transparency = 1
                collisionPart.CastShadow = false
                local collisionOrigin = chunk.collision.origin
                collisionPart.CFrame = collisionOrigin and meshPackageCFrame(collisionOrigin)
                    or meshPackageCFrame(chunk.origin)
                collisionPart:SetAttribute("RBLXTerrainGenerated", true)
                collisionPart:SetAttribute("RBLXTerrainCollisionProxy", true)
                collisionPart:SetAttribute("RBLXTerrainCollisionPiece", stableIndex)
                collisionPart:SetAttribute("RBLXTerrainCollisionVoxelSize", chunk.collision.voxel_size_studs or 0)
                collisionPart.Parent = chunkModel
                meshWriteCount += 1
            end
        end

        pcall(function()
            -- Single-tier and legacy chunks use Roblox's distant composite.
            -- Dynamic v2/v3 chunks use the explicit camera-distance controller.
            chunkModel.LevelOfDetail = isDynamicPackage
                and Enum.ModelLevelOfDetail.Disabled
                or Enum.ModelLevelOfDetail.SLIM
        end)
        chunkModel:SetAttribute("RBLXTerrainLODTier", isDynamicPackage and -1 or tiers[1])
        placedChunks += 1
        if placedChunks % batchSize == 0 then
            setStatus(string.format(
                "Creating terrain mesh chunks: %d/%d (%.1f%%)",
                placedChunks, #manifest.chunks, placedChunks / #manifest.chunks * 100
            ))
            task.wait()
        end
    end
    if not importCancelled then
        setStatus(string.format(
            "Placed %d terrain mesh chunks for %s using %s; volumetric collision %s.",
            placedChunks,
            manifest.source_name,
            isDynamicPackage and "camera-distance LOD" or ("legacy LOD" .. tostring(tiers[1])),
            useCollision and ("enabled (" .. requestedCollision .. ")") or "disabled"
        ))
    end
end

local STARTER_ASSET_PRESETS = {
    tree_deciduous = {kind="tree", radius=7.0, height=22, color=Color3.fromRGB(67,115,54)},
    tree_pine = {kind="pine", radius=6.0, height=25, color=Color3.fromRGB(48,91,62)},
    tree_tropical = {kind="tropical", radius=8.0, height=24, color=Color3.fromRGB(38,128,73)},
    tree_willow = {kind="willow", radius=7.5, height=20, color=Color3.fromRGB(113,145,75)},
    tree_dead = {kind="dead", radius=5.0, height=18, color=Color3.fromRGB(88,75,62)},
    tree_cedar = {kind="cedar", radius=6.5, height=30, color=Color3.fromRGB(49,94,64)},
    tree_birch = {kind="birch", radius=6.2, height=22, color=Color3.fromRGB(114,143,91)},
    tree_maple = {kind="maple", radius=6.8, height=20, color=Color3.fromRGB(91,126,57)},
    rock_boulder = {kind="rock", radius=4.0, color=Color3.fromRGB(105,108,111)},
    rock_basalt = {kind="rock", radius=4.2, color=Color3.fromRGB(52,59,66)},
    rock_scree = {kind="scree", radius=2.2, color=Color3.fromRGB(127,126,120)},
    rock_sandstone = {kind="rock", radius=4.5, color=Color3.fromRGB(156,111,79)},
    rock_granite = {kind="rock", radius=5.4, color=Color3.fromRGB(117,119,123)},
    rock_limestone = {kind="rock", radius=5.1, color=Color3.fromRGB(181,173,146)},
    rock_mossy = {kind="rock", radius=4.2, color=Color3.fromRGB(91,112,78)},
    rock_columnar_basalt = {kind="columnar", radius=6.0, color=Color3.fromRGB(48,57,66)},
    vegetation_bush = {kind="bush", radius=2.3, color=Color3.fromRGB(70,117,57)},
    vegetation_fern = {kind="fern", radius=1.7, color=Color3.fromRGB(60,132,73)},
    vegetation_reeds = {kind="reeds", radius=1.6, color=Color3.fromRGB(128,139,70)},
    vegetation_grass = {kind="grass", radius=1.3, color=Color3.fromRGB(95,141,65)},
    vegetation_cactus = {kind="cactus", radius=1.8, color=Color3.fromRGB(51,119,82)},
    vegetation_tropical = {kind="bush", radius=2.1, color=Color3.fromRGB(44,137,82)},
    vegetation_alpine = {kind="bush", radius=1.8, color=Color3.fromRGB(118,132,91)},
    vegetation_volcanic = {kind="bush", radius=1.6, color=Color3.fromRGB(100,91,71)},
    vegetation_moss = {kind="moss", radius=1.5, color=Color3.fromRGB(65,112,58)},
    vegetation_wildflowers = {kind="flowers", radius=1.8, color=Color3.fromRGB(176,123,126)},
    vegetation_bamboo = {kind="bamboo", radius=2.8, color=Color3.fromRGB(96,137,65)},
    vegetation_forest_floor = {kind="forest_floor", radius=2.0, color=Color3.fromRGB(63,118,74)},
    riverbank_reeds = {kind="reeds", radius=1.8, color=Color3.fromRGB(128,139,70)},
    riverbank_cattails = {kind="cattails", radius=1.9, color=Color3.fromRGB(112,129,69)},
    riverbank_sedge = {kind="grass", radius=1.5, color=Color3.fromRGB(119,145,75)},
    riverbank_willow_shrub = {kind="bush", radius=2.4, color=Color3.fromRGB(91,125,66)},
    debris_fallen_log = {kind="log", radius=4.5, color=Color3.fromRGB(99,72,48)},
    debris_stump = {kind="stump", radius=2.0, color=Color3.fromRGB(111,83,57)},
    debris_branch_pile = {kind="branches", radius=2.8, color=Color3.fromRGB(104,78,53)},
    debris_driftwood = {kind="driftwood", radius=3.0, color=Color3.fromRGB(151,126,93)},
    ice_boulder = {kind="ice", radius=4.5, color=Color3.fromRGB(163,205,222)},
    ice_spire = {kind="ice_spire", radius=3.0, color=Color3.fromRGB(177,221,237)},
    ice_scree = {kind="ice_scree", radius=2.4, color=Color3.fromRGB(194,216,218)},
}

local function addStarterPart(model, name, size, cframe, color, material, shape, canCollide)
    local part = Instance.new("Part")
    part.Name = name
    part.Size = size
    part.CFrame = cframe
    part.Color = color
    part.Material = material
    part.Shape = shape
    part.Anchored = true
    part.CanCollide = canCollide == true
    part.CanTouch = false
    part.CanQuery = canCollide == true
    part.TopSurface = Enum.SurfaceType.Smooth
    part.BottomSurface = Enum.SurfaceType.Smooth
    part.Parent = model
    return part
end

local function addLeaf(model, name, position, size, color)
    addStarterPart(model, name, size, CFrame.new(position), color,
        Enum.Material.Grass, Enum.PartType.Ball, false)
end

local function buildStarterAsset(assetKey, preset)
    local model = Instance.new("Model")
    model.Name = assetKey
    model.Archivable = true
    model:SetAttribute("RBLXTerrainGeneratedAsset", true)
    model:SetAttribute("RBLXTerrainAssetKey", assetKey)
    model:SetAttribute("RBLXTerrainAssetVersion", 2)
    model:SetAttribute("RBLXTerrainAssetStyle", "ParametricReference")
    model:SetAttribute("RBLXTerrainLODPolicy", "RobloxSLIM")
    model:SetAttribute("RBLXTerrainCollisionRadiusStuds", preset.radius)
    local pivot = addStarterPart(model, "GroundPivot", Vector3.new(0.2,0.2,0.2),
        CFrame.new(), Color3.new(1,1,1), Enum.Material.SmoothPlastic,
        Enum.PartType.Block, false)
    pivot.Transparency = 1
    model.PrimaryPart = pivot

    local function shade(factor)
        local target = factor >= 0
            and Color3.fromRGB(190, 205, 150)
            or Color3.fromRGB(30, 44, 28)
        return preset.color:Lerp(target, math.min(0.24, math.abs(factor)))
    end
    local function leaf(name, position, size, yaw, pitch)
        return addStarterPart(
            model, name, size,
            CFrame.new(position) * CFrame.Angles(pitch or 0, yaw or 0, 0),
            shade((#name % 5 - 2) * 0.045),
            Enum.Material.Grass, Enum.PartType.Ball, false
        )
    end
    local function trunkSegment(name, width, height, y, lean, tint)
        return addStarterPart(
            model, name, Vector3.new(width, height, width),
            CFrame.new(0, y, 0) * CFrame.Angles(0, 0, lean or 0),
            Color3.fromRGB(103 + tint, 76 + tint, 51 + tint),
            Enum.Material.Wood, Enum.PartType.Block, true
        )
    end
    local function branch(name, angle, y, length, rise, thickness)
        local middle = Vector3.new(
            math.cos(angle) * length * 0.5, y + rise * 0.5,
            math.sin(angle) * length * 0.5
        )
        local part = addStarterPart(
            model, name, Vector3.new(thickness, length, thickness),
            CFrame.new(middle) * CFrame.Angles(
                -math.sin(angle) * 0.28, 0,
                math.cos(angle) * 0.28
            ),
            Color3.fromRGB(111, 81, 54), Enum.Material.Wood,
            Enum.PartType.Block, false
        )
        return part
    end

    if preset.kind == "tree" or preset.kind == "pine" or preset.kind == "cedar" or
        preset.kind == "birch" or preset.kind == "maple" or preset.kind == "tropical" or
        preset.kind == "willow" or preset.kind == "dead" then
        local height = preset.height
        local segmentHeight = height / 4
        for segment = 1, 4 do
            local width = 1.8 - segment * 0.22
            trunkSegment(
                "TrunkSegment" .. tostring(segment), width, segmentHeight + 0.25,
                segmentHeight * (segment - 0.5),
                (segment % 2 == 0 and 1 or -1) * 0.018, (segment - 2) * 2
            )
        end
        if preset.kind == "pine" or preset.kind == "cedar" then
            for tier = 1, 5 do
                local y = height * (0.26 + tier * 0.135)
                local radius = (preset.kind == "cedar" and 4.8 or 6.1) * (1 - tier * 0.145)
                leaf("NeedleCore" .. tier, Vector3.new(0, y, 0),
                    Vector3.new(radius * 1.5, height * 0.23, radius * 1.5),
                    tier * 0.17, 0)
                for index = 1, 7 do
                    local angle = (index - 1) * math.pi * 2 / 7 + tier * 0.21
                    leaf("NeedleCluster" .. tier .. "_" .. index,
                        Vector3.new(math.cos(angle) * radius * 0.56, y - height * 0.025,
                            math.sin(angle) * radius * 0.56),
                        Vector3.new(radius * 0.85, height * 0.19, radius * 0.85),
                        angle, 0)
                end
            end
        elseif preset.kind == "tropical" then
            leaf("PalmCrownHeart", Vector3.new(0,height*0.91,0), Vector3.new(3.2,3.2,3.2), 0, 0)
            for frond = 1, 9 do
                local angle = (frond - 1) * math.pi * 2 / 9
                local length = 7.0 + (frond % 3) * 0.8
                for segment = 1, 3 do
                    local t = segment / 3
                    local distance = length * t * 0.5
                    local y = height * 0.88 - t * (2.0 + (frond % 2))
                    leaf("PalmFrond" .. frond .. "_" .. segment,
                        Vector3.new(math.cos(angle) * distance, y, math.sin(angle) * distance),
                        Vector3.new(4.4 * (1 - t * 0.34), 0.85, 2.0 * (1 - t * 0.2)),
                        angle, 0.18 * t)
                end
            end
        elseif preset.kind == "willow" then
            leaf("WillowCrownCore", Vector3.new(0,height*0.84,0), Vector3.new(8,5,8), 0, 0)
            for branchIndex = 1, 12 do
                local angle = (branchIndex - 1) * math.pi / 6
                local radius = 5.5 + (branchIndex % 3) * 0.45
                for segment = 1, 3 do
                    local t = segment / 3
                    leaf("WillowTendril" .. branchIndex .. "_" .. segment,
                        Vector3.new(math.cos(angle) * radius, height * (0.76 - t * 0.31),
                            math.sin(angle) * radius),
                        Vector3.new(2.3, 4.0 + t * 1.7, 2.1),
                        angle, 0.12 * t)
                end
            end
        elseif preset.kind == "dead" then
            for index = 1, 7 do
                local angle = (index - 1) * math.pi * 2 / 7
                branch("DeadBranch" .. index, angle,
                    height * (0.44 + (index % 3) * 0.09),
                    5.0 + (index % 3), 2.5 + (index % 2) * 1.6, 0.55)
            end
            for index = 1, 3 do
                addStarterPart(model, "BrokenCrown" .. index,
                    Vector3.new(0.45, 4.0 + index, 0.45),
                    CFrame.new((index - 2) * 1.2, height * 0.87, 0)
                        * CFrame.Angles(0, 0, (index - 2) * 0.24),
                    Color3.fromRGB(91, 68, 49), Enum.Material.Wood,
                    Enum.PartType.Block, false)
            end
        else
            for branchIndex = 1, 7 do
                local angle = (branchIndex - 1) * math.pi * 2 / 7
                branch("CrownBranch" .. branchIndex, angle,
                    height * (0.62 + (branchIndex % 3) * 0.055),
                    4.2 + (branchIndex % 3) * 0.55, 1.8, 0.55)
            end
            leaf("BroadleafCrownCore", Vector3.new(0,height*0.84,0),
                Vector3.new(8.5,8.5,8.5), 0, 0)
            for index = 1, 18 do
                local angle = (index - 1) * math.pi * (3 - math.sqrt(5))
                local radial = 3.0 + (index % 4) * 0.82
                local vertical = height * (0.75 + (index % 5) * 0.035)
                leaf("BroadleafCluster" .. index,
                    Vector3.new(math.cos(angle) * radial, vertical, math.sin(angle) * radial),
                    Vector3.new(4.2 + (index % 3) * 0.8,
                        4.0 + (index % 4) * 0.6, 4.2 + (index % 2) * 0.6),
                    angle, 0.06 * (index % 3))
            end
        end
    elseif preset.kind == "rock" or preset.kind == "scree" or preset.kind == "columnar" then
        local size = preset.kind == "scree" and 3.4 or 7.5
        if preset.kind == "columnar" then
            for index = 1, 9 do
                local angle = (index - 1) * math.pi * 2 / 9
                local height = 7.0 + (index % 4) * 2.5
                local radius = 2.2 + (index % 3) * 0.45
                addStarterPart(model, "BasaltColumn" .. index,
                    Vector3.new(radius, height, radius),
                    CFrame.new(math.cos(angle) * 3.0, height * 0.5, math.sin(angle) * 3.0)
                        * CFrame.Angles(0, angle, (index % 2 == 0 and 1 or -1) * 0.06),
                    preset.color, Enum.Material.Basalt, Enum.PartType.Block, true)
            end
        else
            for index = 1, 7 do
                local angle = (index - 1) * math.pi * 2 / 7
                local offset = preset.kind == "scree" and 1.6 or 1.8
                local massSize = size * (0.58 + (index % 4) * 0.13)
                addStarterPart(model, "RockMass" .. tostring(index),
                    Vector3.new(massSize, massSize * (0.58 + (index % 3) * 0.08), massSize * 0.84),
                    CFrame.new(math.cos(angle) * offset, size * (0.28 + (index % 3) * 0.055),
                        math.sin(angle) * offset)
                        * CFrame.Angles(index * 0.13, angle, index * 0.09),
                    preset.color, Enum.Material.Rock,
                    index % 2 == 0 and Enum.PartType.Wedge or Enum.PartType.Ball, true)
            end
            addStarterPart(model, "RockCrest", Vector3.new(size * 0.72, size * 0.45, size * 0.72),
                CFrame.new(0, size * 0.72, 0) * CFrame.Angles(0.2, 0.4, -0.12),
                shade(-0.08), Enum.Material.Rock, Enum.PartType.Wedge, true)
        end
    elseif preset.kind == "ice" or preset.kind == "ice_spire" or preset.kind == "ice_scree" then
        local height = preset.kind == "ice_spire" and 12 or (preset.kind == "ice_scree" and 2.8 or 6.2)
        local width = preset.kind == "ice_scree" and 3.8 or 4.6
        for index = 1, (preset.kind == "ice" and 7 or 5) do
            local angle = (index - 1) * math.pi * 2 / 7
            local taper = preset.kind == "ice_spire" and (1.0 - index * 0.055) or 1.0
            addStarterPart(model, "IceFacet" .. index,
                Vector3.new(width * taper, height * (0.65 + (index % 3) * 0.12), width * 0.82 * taper),
                CFrame.new(math.cos(angle) * 1.1, height * 0.35, math.sin(angle) * 1.1)
                    * CFrame.Angles(0.12 * index, angle, 0.04 * (index % 2)),
                preset.color, Enum.Material.Ice,
                index % 2 == 0 and Enum.PartType.Wedge or Enum.PartType.Block, false)
        end
    elseif preset.kind == "log" or preset.kind == "driftwood" or preset.kind == "stump" or preset.kind == "branches" then
        if preset.kind == "stump" then
            addStarterPart(model, "BrokenStump", Vector3.new(2.2,4.2,2.2),
                CFrame.new(0,2.1,0) * CFrame.Angles(0.08,0.0,0.03),
                preset.color, Enum.Material.Wood, Enum.PartType.Cylinder, true)
            addStarterPart(model, "CutFace", Vector3.new(2.0,0.18,2.0),
                CFrame.new(0,4.25,0), Color3.fromRGB(158,128,88), Enum.Material.Wood, Enum.PartType.Cylinder, false)
        else
            local count = preset.kind == "branches" and 9 or 3
            for index = 1, count do
                local angle = (index - 1) * math.pi * 2 / count
                local length = preset.kind == "branches" and (3.5 + index % 4) or (7.0 + index % 3 * 2.0)
                local diameter = preset.kind == "branches" and 0.35 or 0.9
                local middle = Vector3.new(math.cos(angle) * 1.3, diameter * 0.5, math.sin(angle) * 1.3)
                addStarterPart(model, "WoodDebris" .. index, Vector3.new(diameter,length,diameter),
                    CFrame.new(middle) * CFrame.Angles(math.pi * 0.5, 0, -angle),
                    preset.color, Enum.Material.Wood, Enum.PartType.Cylinder, preset.kind ~= "branches")
            end
        end
    elseif preset.kind == "cactus" then
        addStarterPart(model, "CactusBody", Vector3.new(1.8,8.5,1.8),
            CFrame.new(0,4.25,0), preset.color, Enum.Material.Grass, Enum.PartType.Cylinder, true)
        for index = 1, 2 do
            local x = index == 1 and -1.25 or 1.25
            local y = index == 1 and 3.5 or 4.5
            local sign = index == 1 and -1 or 1
            addStarterPart(model, "CactusArmStem" .. index, Vector3.new(0.8,3.2,0.8),
                CFrame.new(x,y,0) * CFrame.Angles(0,0,sign * 0.14),
                preset.color, Enum.Material.Grass, Enum.PartType.Cylinder, false)
            addStarterPart(model, "CactusArmTip" .. index, Vector3.new(0.8,2.1,0.8),
                CFrame.new(x + sign*0.6,y + 1.6,0) * CFrame.Angles(0,0,-sign*0.08),
                preset.color, Enum.Material.Grass, Enum.PartType.Cylinder, false)
        end
    else
        local count = (preset.kind == "reeds" or preset.kind == "cattails") and 13
            or ((preset.kind == "grass" or preset.kind == "fern" or preset.kind == "forest_floor") and 12 or 10)
        for index = 1, count do
            local angle = (index - 1) * math.pi * (3 - math.sqrt(5))
            local radius = preset.radius * (0.35 + (index % 4) * 0.19)
            local height = (preset.kind == "reeds" or preset.kind == "cattails")
                and (4.5 + index % 5) or (2.4 + index % 4 * 0.48)
            local x, z = math.cos(angle)*radius, math.sin(angle)*radius
            if preset.kind == "moss" then
                addStarterPart(model, "MossPad" .. index, Vector3.new(3.0,0.28,2.5),
                    CFrame.new(x,0.14,z) * CFrame.Angles(0,angle,0),
                    shade((index % 5 - 2) * 0.04), Enum.Material.Grass, Enum.PartType.Ball, false)
            elseif preset.kind == "bamboo" then
                for stalk = 1, 3 do
                    local stalkX = x + (stalk - 2) * 0.55
                    local stalkHeight = 8.0 + ((index + stalk) % 5) * 1.8
                    addStarterPart(model, "BambooStalk" .. index .. "_" .. stalk,
                        Vector3.new(0.48,stalkHeight,0.48),
                        CFrame.new(stalkX,stalkHeight*0.5,z)
                            * CFrame.Angles(0,angle,((index + stalk) % 3 - 1) * 0.025),
                        shade(0.02), Enum.Material.Grass, Enum.PartType.Cylinder, false)
                end
            elseif preset.kind == "flowers" then
                addStarterPart(model, "FlowerStem" .. index, Vector3.new(0.16,height,0.16),
                    CFrame.new(x,height*0.5,z), Color3.fromRGB(76,116,56),
                    Enum.Material.Grass, Enum.PartType.Cylinder, false)
                addLeaf(model, "FlowerHead" .. index,
                    Vector3.new(x,height,z), Vector3.new(0.95,0.55,0.95),
                    index % 2 == 0 and preset.color or Color3.fromRGB(226,199,129))
            elseif preset.kind == "grass" or preset.kind == "reeds" or preset.kind == "cattails" then
                addStarterPart(model, "Blade" .. tostring(index),
                    Vector3.new(0.24,height,0.24),
                    CFrame.new(x,height*0.5,z) * CFrame.Angles(0,angle,math.cos(angle)*0.12),
                    shade((index % 4 - 2) * 0.04), Enum.Material.Grass, Enum.PartType.Block, false)
                if preset.kind == "cattails" then
                    addStarterPart(model, "CattailHead" .. index, Vector3.new(0.45,1.25,0.45),
                        CFrame.new(x,height + 0.45,z), Color3.fromRGB(111,74,45),
                        Enum.Material.Wood, Enum.PartType.Cylinder, false)
                end
            elseif preset.kind == "fern" or preset.kind == "forest_floor" then
                for frond = 1, 3 do
                    leaf("Fern" .. index .. "_" .. frond,
                        Vector3.new(x * frond * 0.36, height * frond * 0.36,
                            z * frond * 0.36),
                        Vector3.new(2.8,0.65,1.1), angle, 0.12 * frond)
                end
            else
                leaf("LeafClump" .. tostring(index), Vector3.new(x,height*0.4,z),
                    Vector3.new(2.8 + (index % 3) * 0.5,2.0,2.8), angle, 0.0)
            end
        end
    end
    model:SetAttribute("RBLXTerrainPartCount", #model:GetDescendants())
    local lod0 = Instance.new("Model")
    lod0.Name = "RBLXTerrainLOD0"
    for _, child in ipairs(model:GetChildren()) do
        if child ~= pivot then child.Parent = lod0 end
    end
    lod0.Parent = model
    local lod1 = Instance.new("Model")
    lod1.Name = "RBLXTerrainLOD1"
    lod1.Parent = model
    local lod2 = Instance.new("Model")
    lod2.Name = "RBLXTerrainLOD2"
    lod2.Parent = model
    local height = preset.height or 8
    if preset.kind == "tree" or preset.kind == "pine" or preset.kind == "cedar" or
        preset.kind == "birch" or preset.kind == "maple" or preset.kind == "tropical" or
        preset.kind == "willow" or preset.kind == "dead" then
        addStarterPart(lod1, "Trunk", Vector3.new(1.1,height,1.1),
            CFrame.new(0,height*0.5,0), Color3.fromRGB(103,76,51),
            Enum.Material.Wood, Enum.PartType.Block, true)
        addLeaf(lod1, "Canopy", Vector3.new(0,height*0.78,0),
            Vector3.new(preset.radius*2.1,height*0.48,preset.radius*2.1), preset.color)
        addStarterPart(lod2, "Trunk", Vector3.new(1.4,height*0.75,1.4),
            CFrame.new(0,height*0.375,0), Color3.fromRGB(103,76,51),
            Enum.Material.Wood, Enum.PartType.Block, false)
        addLeaf(lod2, "Canopy", Vector3.new(0,height*0.79,0),
            Vector3.new(preset.radius*2.4,height*0.42,preset.radius*2.4), preset.color)
    elseif preset.kind == "rock" or preset.kind == "scree" or preset.kind == "columnar" then
        local size = preset.kind == "scree" and 3.4 or 7.5
        addStarterPart(lod1, "Rock", Vector3.new(size*1.8,size*1.15,size*1.55),
            CFrame.new(0,size*0.52,0), preset.color, Enum.Material.Rock, Enum.PartType.Ball, false)
        addStarterPart(lod2, "Rock", Vector3.new(size*2.0,size*0.85,size*1.7),
            CFrame.new(0,size*0.42,0), preset.color, Enum.Material.Rock, Enum.PartType.Ball, false)
    elseif preset.kind == "ice" or preset.kind == "ice_spire" or preset.kind == "ice_scree" then
        local size = preset.radius * 1.7
        addStarterPart(lod1, "IceMass", Vector3.new(size,size*1.2,size),
            CFrame.new(0,size*0.55,0), preset.color, Enum.Material.Ice, Enum.PartType.Wedge, false)
        addStarterPart(lod2, "IceMass", Vector3.new(size*1.3,size*0.8,size*1.2),
            CFrame.new(0,size*0.4,0), preset.color, Enum.Material.Ice, Enum.PartType.Ball, false)
    elseif preset.kind == "log" or preset.kind == "driftwood" or preset.kind == "stump" or preset.kind == "branches" then
        addStarterPart(lod1, "WoodMass", Vector3.new(1.0,5.5,1.0),
            CFrame.new(0,0.55,0), preset.color, Enum.Material.Wood, Enum.PartType.Cylinder, false)
        addStarterPart(lod2, "WoodMass", Vector3.new(1.4,4.0,1.4),
            CFrame.new(0,0.7,0), preset.color, Enum.Material.Wood, Enum.PartType.Cylinder, false)
    else
        local size = math.max(1.5, preset.radius * (preset.kind == "grass" and 1.1 or 1.5))
        addLeaf(lod1, "Foliage", Vector3.new(0,size*0.5,0),
            Vector3.new(size*1.5,size,size*1.5), preset.color)
        addLeaf(lod2, "Foliage", Vector3.new(0,size*0.38,0),
            Vector3.new(size*1.8,size*0.72,size*1.8), preset.color)
    end
    return model
end
local function generateMissingStarterAssets()
    if importing then
        return
    end
    local assetFolder = ServerStorage:FindFirstChild("RBLXTerrainAssets")
    if assetFolder and not assetFolder:IsA("Folder") then
        setStatus("ServerStorage/RBLXTerrainAssets exists but is not a Folder. Nothing was generated.")
        return
    end
    local recording = ChangeHistoryService:TryBeginRecording(
        "RBLXTerrainEnvironmentAssetGeneration",
        "Generate RBLX Terrain Parametric Environment Templates"
    )
    if not recording then
        setStatus("Could not start an Undo recording. No starter assets were generated.")
        return
    end
    local created, skipped, writes = 0, 0, 0
    local ok, err = pcall(function()
        if not assetFolder then
            assetFolder = Instance.new("Folder")
            assetFolder.Name = "RBLXTerrainAssets"
            assetFolder.Parent = ServerStorage
            writes += 1
        end
        for assetKey, preset in pairs(STARTER_ASSET_PRESETS) do
            local existing = assetFolder:FindFirstChild(assetKey)
            if existing then
                skipped += 1
            else
                local model = buildStarterAsset(assetKey, preset)
                model.Parent = assetFolder
                created += 1
                writes += 1
            end
        end
    end)
    local finishOperation = writes > 0
        and Enum.FinishRecordingOperation.Commit
        or Enum.FinishRecordingOperation.Cancel
    local finishOk, finishError = pcall(function()
        ChangeHistoryService:FinishRecording(recording, finishOperation)
    end)
    if not finishOk then
        setStatus("Starter assets were generated, but Studio could not finalize Undo: " .. tostring(finishError))
    elseif not ok then
        setStatus("Starter asset generation failed after " .. tostring(created) .. " Models: " .. tostring(err) ..
            ". One Studio Undo reverts partial changes.")
    else
        setStatus(string.format(
            "Generated %d parametric reference Models; preserved %d existing templates. Replace any reference template with a project-authored Model or MeshPart to supply final art.",
            created, skipped
        ))
    end
end

generateAssetsButton.Activated:Connect(generateMissingStarterAssets)

publishEnvironmentLodButton.Activated:Connect(function()
    if importing then return end
    importing = true
    cancelRequested = false
    environmentWriteCount = 0
    publishEnvironmentLodButton.Active = false
    generateAssetsButton.Active = false
    environmentButton.Active = false
    importButton.Active = false
    buildButton.Active = false
    local recording = ChangeHistoryService:TryBeginRecording(
        "RBLXTerrainStudioEnvironmentLODAssets",
        "Publish RBLX Terrain Environment LOD Assets"
    )
    if not recording then
        importing = false
        publishEnvironmentLodButton.Active = true
        generateAssetsButton.Active = true
        environmentButton.Active = imported ~= nil and imported.environment ~= nil
        importButton.Active = true
        buildButton.Active = imported ~= nil
        setStatus("Could not start a Studio Undo recording. No environment LOD assets were published.")
        return
    end
    local ok, err = pcall(publishEnvironmentLodAssets)
    local finishOperation = environmentWriteCount > 0
        and Enum.FinishRecordingOperation.Commit
        or Enum.FinishRecordingOperation.Cancel
    local finishOk, finishError = pcall(function()
        ChangeHistoryService:FinishRecording(recording, finishOperation)
    end)
    if not finishOk then
        setStatus("Environment LOD publishing finished, but Studio could not finalize its Undo record: " .. tostring(finishError))
    elseif not ok then
        setStatus("Environment LOD publishing stopped after " .. tostring(environmentWriteCount) ..
            " registry change(s): " .. tostring(err) ..
            ". Any uploaded Models remain in the creator inventory.")
    end
    importing = false
    publishEnvironmentLodButton.Active = true
    generateAssetsButton.Active = true
    environmentButton.Active = imported ~= nil and imported.environment ~= nil
    importButton.Active = true
    buildButton.Active = imported ~= nil
end)


local function indexSelectedFiles(files)
    local byName = {}
    for _, file in ipairs(files) do
        if file:IsA("File") then
            if byName[file.Name] then
                error("Duplicate selected file name: " .. file.Name)
            end
            byName[file.Name] = file
        end
    end
    return byName
end

local function selectAliasFiles(fileIndex, aliases, label)
    if type(aliases) ~= "table" then
        error(label .. " is missing its file_aliases table")
    end
    local subset = {}
    local selectedAliases = {}
    for logicalName, stagedName in pairs(aliases) do
        if type(logicalName) ~= "string" or type(stagedName) ~= "string" or stagedName == "" then
            error(label .. " contains an invalid file alias")
        end
        if selectedAliases[stagedName] then
            error(label .. " maps more than one dependency to " .. stagedName)
        end
        selectedAliases[stagedName] = true
        local file = fileIndex[stagedName]
        if not file then
            error("StudioHandoff.json requires selecting " .. stagedName .. " for " .. label)
        end
        table.insert(subset, file)
    end
    return subset
end

local function validateWorldHandoff(files, foundationDepth)
    local fileIndex = indexSelectedFiles(files)
    local handoffFile = fileIndex["StudioHandoff.json"]
    if not handoffFile then
        error("Select the root StudioHandoff.json with every file listed in studio_import_files.")
    end
    local handoff = decodeJson(handoffFile:GetBinaryContents(), "StudioHandoff.json")
    if type(handoff) ~= "table" or
        handoff.format ~= "RBLX Terrain Studio Handoff" or handoff.format_version ~= 2 or
        handoff.validation_valid ~= true or handoff.status == "ERROR" or
        type(handoff.package_id) ~= "string" or #handoff.package_id ~= 64 or
        type(handoff.studio_import) ~= "table" or
        handoff.studio_import.mode ~= "MULTISELECT_FLAT_FILES" then
        error("StudioHandoff.json is unsupported or its Blender package audit did not pass.")
    end
    local continuity = handoff.tile_continuity
    if type(continuity) ~= "table" or continuity.status == "ERROR" or
        type(continuity.errors) ~= "table" or #continuity.errors > 0 then
        error("StudioHandoff.json contains a failed or missing neighboring-tile continuity audit.")
    end
    if handoff.partial_export == true or
        tonumber(handoff.exported_tile_count) ~= tonumber(handoff.expected_tile_count) then
        error("A partial tile export cannot be imported as a complete world. Export every expected tile first.")
    end
    if type(handoff.tiles) ~= "table" or #handoff.tiles == 0 or
        #handoff.tiles ~= tonumber(handoff.expected_tile_count) then
        error("StudioHandoff.json tile count does not match the expected complete world.")
    end
    if type(handoff.studio_import_files) ~= "table" then
        error("StudioHandoff.json is missing its required Studio import file list.")
    end
    local requiredAliases = {}
    for _, fileName in ipairs(handoff.studio_import_files) do
        if type(fileName) ~= "string" or not fileIndex[fileName] or requiredAliases[fileName] then
            error("Required Studio handoff file is missing, duplicated or invalid: " .. tostring(fileName))
        end
        requiredAliases[fileName] = true
    end

    local foundation = math.clamp(foundationDepth, 0, 2048)
    if foundation % 4 ~= 0 then
        error("Foundation depth must be divisible by 4 studs.")
    end
    local tiles = {}
    local seenNames, seenPositions, seenAliases = {}, {}, {}
    local minimumRow, minimumColumn = math.huge, math.huge
    local maximumRow, maximumColumn = -1, -1
    for index, descriptor in ipairs(handoff.tiles) do
        if cancelRequested then
            importCancelled = true
            error("World handoff preflight cancelled before any write")
        end
        if type(descriptor) ~= "table" or type(descriptor.name) ~= "string" or
            not descriptor.name:match("^[%w_%-]+$") or seenNames[descriptor.name] or
            type(descriptor.origin) ~= "table" or type(descriptor.size) ~= "table" or
            type(descriptor.row) ~= "number" or descriptor.row < 0 or descriptor.row % 1 ~= 0 or
            type(descriptor.column) ~= "number" or descriptor.column < 0 or descriptor.column % 1 ~= 0 then
            error("StudioHandoff.json contains an invalid or duplicate tile descriptor at index " .. tostring(index))
        end
        seenNames[descriptor.name] = true
        minimumRow = math.min(minimumRow, descriptor.row)
        minimumColumn = math.min(minimumColumn, descriptor.column)
        maximumRow = math.max(maximumRow, descriptor.row)
        maximumColumn = math.max(maximumColumn, descriptor.column)
        local positionKey = tostring(descriptor.row) .. ":" .. tostring(descriptor.column)
        if seenPositions[positionKey] then
            error("StudioHandoff.json contains duplicate row/column tile coordinates.")
        end
        seenPositions[positionKey] = true
        local aliases = descriptor.file_aliases
        for _, requiredName in ipairs({
            "Height.raw16", "Colormap.raw24", "Height.json",
            "palette.json", "Biome.raw8", "Geology.json",
        }) do
            if type(aliases) ~= "table" or type(aliases[requiredName]) ~= "string" then
                error("Tile " .. descriptor.name .. " is missing required dependency alias " .. requiredName)
            end
        end
        for _, stagedName in pairs(aliases) do
            if type(stagedName) ~= "string" or string.sub(stagedName, 1, 14) ~= "StudioImport_" or
                not requiredAliases[stagedName] then
                error("Tile " .. descriptor.name .. " references a staged file not listed in studio_import_files: " .. tostring(stagedName))
            end
            if seenAliases[stagedName] then
                error("StudioHandoff.json reuses a staged tile filename: " .. tostring(stagedName))
            end
            seenAliases[stagedName] = true
        end
        local tileFiles = selectAliasFiles(fileIndex, aliases, descriptor.name)
        local data = prepareFiles(tileFiles, aliases)
        data.tileName = descriptor.name
        data.packageId = handoff.package_id
        if math.abs(tonumber(data.metadata.tile_origin_x_studs) - tonumber(descriptor.origin.x_studs)) > 0.01 or
            math.abs(tonumber(data.metadata.tile_origin_z_studs) - tonumber(descriptor.origin.z_studs)) > 0.01 or
            math.abs(tonumber(data.metadata.width_studs) - tonumber(descriptor.size.x_studs)) > 0.01 or
            math.abs(tonumber(data.metadata.depth_studs) - tonumber(descriptor.size.z_studs)) > 0.01 then
            error("Tile " .. descriptor.name .. " Height.json does not match its StudioHandoff.json bounds.")
        end
        validateNativeTerrainTarget(data, foundation)
        validateEnvironmentDependencies(data)
        table.insert(tiles, {
            descriptor = descriptor,
            aliases = aliases,
            files = tileFiles,
        })
        setStatus(string.format("Preflight validated tile %d/%d: %s", index, #handoff.tiles, descriptor.name))
        task.wait()
    end

    if minimumRow ~= 0 or minimumColumn ~= 0 or
        (maximumRow + 1) * (maximumColumn + 1) ~= #handoff.tiles then
        error("StudioHandoff.json does not contain a complete rectangular tile grid.")
    end
    for row = 0, maximumRow do
        for column = 0, maximumColumn do
            if not seenPositions[tostring(row) .. ":" .. tostring(column)] then
                error("StudioHandoff.json omits tile grid position " .. tostring(row) .. ":" .. tostring(column))
            end
        end
    end

    local function prepareWorldMeshPackage(entry, label)
        if entry == nil then return nil end
        if type(entry) ~= "table" or type(entry.file_aliases) ~= "table" then
            error("Studio handoff " .. label .. " descriptor is invalid.")
        end
        for _, stagedName in pairs(entry.file_aliases) do
            if type(stagedName) ~= "string" or string.sub(stagedName, 1, 14) ~= "StudioImport_" or
                not requiredAliases[stagedName] then
                error(label .. " references a staged file not listed in studio_import_files: " .. tostring(stagedName))
            end
        end
        local packageFiles = selectAliasFiles(fileIndex, entry.file_aliases, label)
        local prepared = prepareMeshPackage(packageFiles, entry.file_aliases)
        validateMeshPackageDestination(prepared)
        return {files = packageFiles, aliases = entry.file_aliases}
    end

    local hydrology = prepareWorldMeshPackage(handoff.hydrology_import, "hydrology package")
    local meshChunks = prepareWorldMeshPackage(handoff.mesh_chunks_import, "custom mesh package")
    return {
        handoff = handoff,
        tiles = tiles,
        hydrology = hydrology,
        meshChunks = meshChunks,
        foundationDepth = foundation,
    }
end

local function performWorldImport(prepared)
    local caveStrength = math.clamp(tonumber(caveInput.Text) or 0, 0, 0.20)
    local foundationDepth = prepared.foundationDepth
    local overhangStrength = math.clamp(tonumber(overhangInput.Text) or 1.0, 0, 2.0)
    importWriteCount, environmentWriteCount, meshWriteCount = 0, 0, 0
    importCancelled = false

    local recording = ChangeHistoryService:TryBeginRecording(
        "RBLXTerrainStudioWorldImport",
        "Import Complete RBLX Terrain World"
    )
    if not recording then
        error("Could not start a Studio Undo recording. No world changes were made.")
    end
    local ok, err = pcall(function()
        for index, tile in ipairs(prepared.tiles) do
            if cancelRequested then
                importCancelled = true
                break
            end
            local data = prepareFiles(tile.files, tile.aliases)
            data.tileName = tile.descriptor.name
            data.packageId = prepared.handoff.package_id
            setStatus(string.format("Importing Terrain tile %d/%d: %s", index, #prepared.tiles, data.tileName))
            buildVoxelTile(data, caveStrength, foundationDepth, overhangStrength)
            if importCancelled then break end
            markNativeTerrainTile(data, foundationDepth)
            if data.environment and #data.environment.instances > 0 then
                setStatus("Placing environment assets for " .. data.tileName)
                placeEnvironmentInstances(data)
            end
            if importCancelled then break end
            task.wait()
        end
        if not importCancelled and prepared.hydrology then
            setStatus("Placing river, lake, waterfall and runoff geometry")
            local packageData = prepareMeshPackage(prepared.hydrology.files, prepared.hydrology.aliases)
            placeMeshPackage(packageData)
        end
        if not importCancelled and prepared.meshChunks then
            setStatus("Placing custom terrain MeshPart chunks")
            local packageData = prepareMeshPackage(prepared.meshChunks.files, prepared.meshChunks.aliases)
            placeMeshPackage(packageData)
        end
    end)
    local writes = importWriteCount + environmentWriteCount + meshWriteCount
    local finishOperation = writes > 0
        and Enum.FinishRecordingOperation.Commit
        or Enum.FinishRecordingOperation.Cancel
    local finishOk, finishError = pcall(function()
        ChangeHistoryService:FinishRecording(recording, finishOperation)
    end)
    if not finishOk then
        setStatus("World import finished but Studio could not finalize Undo: " .. tostring(finishError))
    elseif not ok then
        setStatus("World import stopped after " .. tostring(writes) ..
            " recorded change(s): " .. tostring(err) ..
            ". One Studio Undo reverts all imported Terrain, environment and mesh changes.")
    elseif importCancelled then
        setStatus("World import cancelled after " .. tostring(writes) ..
            " change(s). One Studio Undo reverts the partial world import.")
    else
        setStatus(string.format(
            "World import complete: %d Terrain write blocks across %d tiles, %d environment changes and %d mesh changes. Read-back ran for every Terrain tile. One Studio Undo removes the import.",
            importWriteCount, #prepared.tiles, environmentWriteCount, meshWriteCount
        ))
    end
end

local function setWorldImportControlsEnabled(enabled)
    worldHandoffButton.Active = enabled
    publishEnvironmentLodButton.Active = enabled
    importButton.Active = enabled
    buildButton.Active = enabled and imported ~= nil
    environmentButton.Active = enabled and imported ~= nil and imported.environment ~= nil
    generateAssetsButton.Active = enabled
    selectMeshButton.Active = enabled
    placeMeshButton.Active = enabled and importedMesh ~= nil
    publishMeshButton.Active = enabled and importedMesh ~= nil
    cancelButton.Active = true
end

worldHandoffButton.Activated:Connect(function()
    if importing then return end
    local ok, files = pcall(function()
        return StudioService:PromptImportFilesAsync({"json", "raw16", "raw24", "raw8", "meshbin", "rgba"})
    end)
    if not ok then
        setStatus("World handoff file selection failed: " .. tostring(files))
        return
    end
    if files == nil then
        setStatus("Studio rejected the selection because at least one file exceeds its 100 MB per-file import limit. Reduce the package size and retry.")
        return
    end
    if #files == 0 then
        setStatus("No Studio handoff files selected.")
        return
    end
    importing = true
    cancelRequested = false
    importCancelled = false
    setWorldImportControlsEnabled(false)
    setStatus("Validating StudioHandoff.json and every selected world dependency before writing.")
    local foundationDepth = tonumber(foundationInput.Text) or 64
    local preflightOk, prepared = pcall(validateWorldHandoff, files, foundationDepth)
    if not preflightOk then
        local wasCancelled = importCancelled or cancelRequested
        importing = false
        importCancelled = false
        cancelRequested = false
        setWorldImportControlsEnabled(true)
        setStatus(wasCancelled and "World handoff preflight cancelled before any writes." or
            ("World handoff rejected before import: " .. tostring(prepared)))
        return
    end
    local importOk, importError = pcall(performWorldImport, prepared)
    if not importOk then
        setStatus("World import could not start: " .. tostring(importError))
    end
    importing = false
    cancelRequested = false
    setWorldImportControlsEnabled(true)
end)

environmentButton.Activated:Connect(function()
    if importing then
        return
    end
    if not imported or not imported.environment then
        setStatus("Select Instances.json together with the matching terrain tile files.")
        return
    end
    importing = true
    cancelRequested = false
    importCancelled = false
    environmentWriteCount = 0
    generateAssetsButton.Active = false
    importButton.Active = false
    buildButton.Active = false
    environmentButton.Active = false
    generateAssetsButton.Active = false
    local recording = ChangeHistoryService:TryBeginRecording(
        "RBLXTerrainStudioEnvironmentImport",
        "Place RBLX Terrain Environment Instances"
    )
    if not recording then
        importing = false
        importButton.Active = true
        buildButton.Active = true
        environmentButton.Active = true
        generateAssetsButton.Active = true
        setStatus("Could not start a Studio undo recording. No environment instances were placed.")
        return
    end
    local ok, err = pcall(placeEnvironmentInstances, imported)
    local finishOperation = environmentWriteCount > 0
        and Enum.FinishRecordingOperation.Commit
        or Enum.FinishRecordingOperation.Cancel
    local finishOk, finishError = pcall(function()
        ChangeHistoryService:FinishRecording(recording, finishOperation)
    end)
    if not finishOk then
        setStatus("Environment placement finished, but Studio could not finalize its undo record: " .. tostring(finishError))
    elseif not ok then
        setStatus("Environment placement failed after " .. tostring(environmentWriteCount) ..
            " change(s): " .. tostring(err) .. ". Use one Undo to revert partial changes.")
    end
    importing = false
    importButton.Active = true
    buildButton.Active = true
    environmentButton.Active = imported ~= nil and imported.environment ~= nil
    generateAssetsButton.Active = true
end)

selectMeshButton.Activated:Connect(function()
    if importing then
        return
    end
    local ok, files = pcall(function()
        return StudioService:PromptImportFilesAsync({"meshbin", "json", "rgba"})
    end)
    if not ok then
        setStatus("Mesh package file import failed: " .. tostring(files))
        return
    end
    if not files or #files == 0 then
        setStatus("No mesh package files selected.")
        return
    end
    local success, prepared = pcall(prepareMeshPackage, files)
    if not success then
        importedMesh = nil
        placeMeshButton.Active = false
        publishMeshButton.Active = false
        setStatus("Mesh package rejected: " .. tostring(prepared))
        return
    end
    importedMesh = prepared
    placeMeshButton.Active = true
    publishMeshButton.Active = true
    setStatus(string.format(
        "Loaded mesh package %s: %d chunks, %s LOD, collision %s.",
        prepared.manifest.source_name,
        prepared.manifest.chunk_count,
        prepared.manifest.lod.enabled and "three-tier" or "single-tier",
        prepared.manifest.collision.enabled and "available" or "disabled"
    ))
end)

placeMeshButton.Activated:Connect(function()
    if importing then
        return
    end
    if not importedMesh then
        setStatus("Select MeshPackage.json, all referenced .meshbin files and all referenced .rgba texture sidecars first.")
        return
    end
    importing = true
    cancelRequested = false
    importCancelled = false
    meshWriteCount = 0
    cancelRequested = false
    selectMeshButton.Active = false
    placeMeshButton.Active = false
    publishMeshButton.Active = false
    importButton.Active = false
    buildButton.Active = false
    environmentButton.Active = false
    generateAssetsButton.Active = false
    local recording = ChangeHistoryService:TryBeginRecording(
        "RBLXTerrainStudioMeshImport",
        "Place RBLX Terrain Mesh Chunks"
    )
    if not recording then
        importing = false
        selectMeshButton.Active = true
        placeMeshButton.Active = importedMesh ~= nil
        publishMeshButton.Active = importedMesh ~= nil
        importButton.Active = true
        buildButton.Active = true
        environmentButton.Active = imported ~= nil and imported.environment ~= nil
        generateAssetsButton.Active = true
        setStatus("Could not start a Studio undo recording. No terrain mesh chunks were placed.")
        return
    end
    local ok, err = pcall(placeMeshPackage, importedMesh)
    local finishOperation = meshWriteCount > 0
        and Enum.FinishRecordingOperation.Commit
        or Enum.FinishRecordingOperation.Cancel
    local finishOk, finishError = pcall(function()
        ChangeHistoryService:FinishRecording(recording, finishOperation)
    end)
    if not finishOk then
        setStatus("Mesh placement finished, but Studio could not finalize its Undo record: " .. tostring(finishError))
    elseif not ok then
        setStatus("Mesh placement failed after " .. tostring(meshWriteCount) ..
            " change(s): " .. tostring(err) .. ". One Studio Undo reverts partial changes.")
    elseif importCancelled then
        -- placeMeshPackage already set the partial-cancel status.
    end
    importing = false
    selectMeshButton.Active = true
    placeMeshButton.Active = importedMesh ~= nil
    publishMeshButton.Active = importedMesh ~= nil
    importButton.Active = true
    buildButton.Active = imported ~= nil
    environmentButton.Active = imported ~= nil and imported.environment ~= nil
    generateAssetsButton.Active = true
end)

publishMeshButton.Activated:Connect(function()
    if importing then return end
    if not importedMesh then
        setStatus("Select a valid MeshPackage.json, all referenced .meshbin files and all referenced .rgba texture sidecars first.")
        return
    end
    importing = true
    cancelRequested = false
    meshWriteCount = 0
    selectMeshButton.Active = false
    placeMeshButton.Active = false
    publishMeshButton.Active = false
    importButton.Active = false
    buildButton.Active = false
    environmentButton.Active = false
    generateAssetsButton.Active = false
    local recording = ChangeHistoryService:TryBeginRecording(
        "RBLXTerrainStudioMeshAssetPublish",
        "Register RBLX Terrain Persistent Mesh Asset IDs"
    )
    if not recording then
        importing = false
        selectMeshButton.Active = true
        placeMeshButton.Active = importedMesh ~= nil
        publishMeshButton.Active = importedMesh ~= nil
        importButton.Active = true
        buildButton.Active = imported ~= nil
        environmentButton.Active = imported ~= nil and imported.environment ~= nil
        generateAssetsButton.Active = true
        setStatus("Could not start a Studio Undo recording. No persistent asset IDs were written to the place.")
        return
    end
    local ok, err = pcall(publishMeshPackage, importedMesh)
    local finishOperation = meshWriteCount > 0
        and Enum.FinishRecordingOperation.Commit
        or Enum.FinishRecordingOperation.Cancel
    local finishOk, finishError = pcall(function()
        ChangeHistoryService:FinishRecording(recording, finishOperation)
    end)
    if not finishOk then
        setStatus("Asset publishing finished, but Studio could not finalize its Undo record: " .. tostring(finishError))
    elseif not ok then
        setStatus("Asset publishing stopped after " .. tostring(meshWriteCount) ..
            " registry change(s): " .. tostring(err) ..
            ". Any assets already uploaded remain in the creator inventory; registry changes are one Studio Undo.")
    end
    importing = false
    selectMeshButton.Active = true
    placeMeshButton.Active = importedMesh ~= nil
    publishMeshButton.Active = importedMesh ~= nil
    importButton.Active = true
    buildButton.Active = imported ~= nil
    environmentButton.Active = imported ~= nil and imported.environment ~= nil
    generateAssetsButton.Active = true
    cancelRequested = false
end)

importButton.Activated:Connect(function()
    if importing then
        return
    end
    local ok, files = pcall(function()
        return StudioService:PromptImportFilesAsync({"raw16", "raw24", "raw8", "json"})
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
        environmentButton.Active = false
        setStatus(tostring(prepared))
        return
    end
    imported = prepared
    environmentButton.Active = prepared.environment ~= nil
    local environmentNote = prepared.environment
        and string.format(" %d environment placements available.", #prepared.environment.instances)
        or " No Instances.json selected."
    setStatus(string.format(
        "Loaded %d × %d pixels (%d × %d studs). Ready for voxel import.%s",
        prepared.width, prepared.depth,
        prepared.metadata.width_studs, prepared.metadata.depth_studs,
        environmentNote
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
    local overhangStrength = tonumber(overhangInput.Text) or 1.0
    caveStrength = math.clamp(caveStrength, 0, 0.20)
    foundationDepth = math.clamp(foundationDepth, 0, 2048)
    overhangStrength = math.clamp(overhangStrength, 0, 2.0)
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

    local ok, err = pcall(function()
        validateNativeTerrainTarget(imported, foundationDepth)
        buildVoxelTile(imported, caveStrength, foundationDepth, overhangStrength)
        if not importCancelled then
            markNativeTerrainTile(imported, foundationDepth)
        end
    end)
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
        setStatus("Cancellation requested; stopping after the current write/upload operation.")
    end
end)

toggleButton.Click:Connect(function()
    widget.Enabled = not widget.Enabled
end)
