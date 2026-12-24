-- The server sends a spectator the watched group as its own raid, and the name of the one the camera follows
-- as an addon message with the prefix "Spectate" (Spectator.cpp). Nothing here is the player's own, only the experience
-- of the one the camera follows is sent as if it were. The client knows which auras others have, but not for how long:
-- the server sends the times for the followed one and its target with the prefix "SpectateAuras".

local BAR = "Interface\\TargetingFrame\\UI-StatusBar"
local AURAS = 8
local POWER = { [0] = { 0.2, 0.4, 1 }, [1] = { 0.9, 0.2, 0.2 }, [2] = { 1, 0.5, 0.25 }, [3] = { 1, 0.9, 0.2 } }

local watched               -- name of the one the camera follows
local cells = {}
local shown = {}            -- name of the member in each used cell
local times = {}            -- "self" and "target": whose auras, and when each of them ends

-- The stock interface of the own character
local HIDDEN = { "MainMenuBar", "MainMenuBarArtFrame", "MultiBarBottomLeft", "MultiBarBottomRight", "MultiBarLeft",
    "MultiBarRight", "PetActionBarFrame", "ShapeshiftBarFrame", "BonusActionBarFrame", "PlayerFrame", "TargetFrame",
    "PartyMemberFrame1", "PartyMemberFrame2", "PartyMemberFrame3", "PartyMemberFrame4", "BuffFrame", "TemporaryEnchantFrame",
    "ChatFrame1", "ChatFrame2", "ChatFrameMenuButton", "ChatFrame1Tab", "ChatFrame2Tab", "CastingBarFrame", "QuestWatchFrame",
    "DurabilityFrame", "TutorialFrameParent", "TutorialFrame", "FramerateLabel", "UIErrorsFrame", "TicketStatusFrame" }

local function Nothing() end

local function HideStock()
    for _, name in ipairs(HIDDEN) do
        local frame = getglobal(name)
        if frame then
            if frame.UnregisterAllEvents then frame:UnregisterAllEvents() end
            frame:Hide()
            frame.Show = Nothing
        end
    end
end

-- Only what a spectator can use: the menu, the camera, and the number keys for the members
local KEEP = { TOGGLEGAMEMENU = 1, SCREENSHOT = 1, CAMERAZOOMIN = 1, CAMERAZOOMOUT = 1, NAMEPLATES = 1, FRIENDNAMEPLATES = 1,
    ALLNAMEPLATES = 1, MINIMAPZOOMIN = 1, MINIMAPZOOMOUT = 1, TOGGLEWORLDMAP = 1, TOGGLEMUSIC = 1, TOGGLESOUND = 1,
    MASTERVOLUMEUP = 1, MASTERVOLUMEDOWN = 1 }

local function BindKeys()
    for i = GetNumBindings(), 1, -1 do
        local command, key1, key2 = GetBinding(i)
        if command and not KEEP[command] and not string.find(command, "^SPECTATOR") then
            if key2 then SetBinding(key2) end
            if key1 then SetBinding(key1) end
        end
    end
    for i = 1, 5 do SetBinding(tostring(i), "SPECTATOR" .. i) end
end

local function Text(parent, size, justify)
    local text = parent:CreateFontString(nil, "OVERLAY")
    text:SetFont("Fonts\\FRIZQT__.TTF", size, "OUTLINE")
    text:SetJustifyH(justify or "LEFT")
    return text
end

local function Bar(parent, height)
    local bar = CreateFrame("StatusBar", nil, parent)
    bar:SetStatusBarTexture(BAR)
    bar:SetHeight(height)
    bar.back = bar:CreateTexture(nil, "BACKGROUND")
    bar.back:SetAllPoints(bar)
    bar.back:SetTexture(0, 0, 0, 0.6)
    return bar
end

local function Panel(name, parent)
    local panel = CreateFrame("Button", name, parent)
    panel:SetBackdrop({ bgFile = "Interface\\Tooltips\\UI-Tooltip-Background", edgeFile = "Interface\\Tooltips\\UI-Tooltip-Border",
        tile = true, tileSize = 16, edgeSize = 12, insets = { left = 3, right = 3, top = 3, bottom = 3 } })
    panel:SetBackdropColor(0, 0, 0, 0.7)
    return panel
end

function Spectator_Pick(index)
    if shown[index] then SendChatMessage(".spectate " .. shown[index], "SAY") end
end

local function Cell(index)
    if cells[index] then return cells[index] end

    local cell = Panel("SpectatorCell" .. index, UIParent)
    cell.index = index
    cell:SetScript("OnClick", function() Spectator_Pick(this.index) end)
    cell.name = Text(cell, 12)
    cell.name:SetPoint("TOPLEFT", cell, "TOPLEFT", 8, -7)
    cell.level = Text(cell, 10, "RIGHT")
    cell.level:SetPoint("TOPRIGHT", cell, "TOPRIGHT", -8, -8)
    cell.health = Bar(cell, 14)
    cell.health.text = Text(cell.health, 10, "CENTER")
    cell.health.text:SetPoint("CENTER", cell.health, "CENTER", 0, 0)
    cell.power = Bar(cell, 8)
    cell.power:SetPoint("TOPLEFT", cell.health, "BOTTOMLEFT", 0, -2)
    cell.power:SetPoint("TOPRIGHT", cell.health, "BOTTOMRIGHT", 0, -2)
    cell.power.text = Text(cell.power, 9, "CENTER")
    cell.power.text:SetPoint("CENTER", cell.power, "CENTER", 0, 0)
    cell.xp = Bar(cell, 8)
    cell.xp:SetPoint("TOPLEFT", cell.power, "BOTTOMLEFT", 0, -2)
    cell.xp:SetPoint("TOPRIGHT", cell.power, "BOTTOMRIGHT", 0, -2)
    cell.xp:SetStatusBarColor(0.58, 0, 0.55)
    cell.xp.text = Text(cell.xp, 9, "CENTER")
    cell.xp.text:SetPoint("CENTER", cell.xp, "CENTER", 0, 0)
    cell.target = Text(cell, 10)
    cell.auras = {}
    for i = 1, AURAS do
        local icon = cell:CreateTexture(nil, "ARTWORK")
        icon:SetWidth(16)
        icon:SetHeight(16)
        icon:SetPoint("TOPLEFT", cell, "BOTTOMLEFT", 8 + (i - 1) * 18, 24)
        cell.auras[i] = icon
    end
    cells[index] = cell
    return cell
end

-- A party has room for everything; a raid gets one column for each of its groups
local function Place(cell, index, raid, column, row)
    local width, height = 200, 98
    cell:ClearAllPoints()
    if raid then
        width, height = 112, 42
        cell:SetPoint("TOPLEFT", UIParent, "TOPLEFT", 10 + column * (width + 2), -40 - row * (height + 2))
    else
        cell:SetPoint("TOPLEFT", UIParent, "TOPLEFT", 10, -40 - (index - 1) * (height + 4))
    end
    cell:SetWidth(width)
    cell:SetHeight(height)
    cell.health:ClearAllPoints()
    cell.health:SetPoint("TOPLEFT", cell, "TOPLEFT", 7, -21)
    cell.health:SetPoint("TOPRIGHT", cell, "TOPRIGHT", -7, -21)
    cell.health:SetHeight(raid and 9 or 14)
    cell.power:SetHeight(raid and 4 or 8)
    cell.raid = raid
end

local function SetPower(bar, unit)
    local most = UnitManaMax(unit)
    if not most or most <= 0 then bar:Hide() return end
    local color = POWER[UnitPowerType(unit)] or POWER[0]
    bar:SetStatusBarColor(color[1], color[2], color[3])
    bar:SetMinMaxValues(0, most)
    bar:SetValue(UnitMana(unit))
    bar:Show()
end

local function SetHealth(bar, unit)
    local health, most = UnitHealth(unit), UnitHealthMax(unit)
    if not most or most <= 0 then health, most = 0, 1 end
    local part = health / most
    bar:SetMinMaxValues(0, most)
    bar:SetValue(health)
    bar:SetStatusBarColor(part < 0.5 and 1 or 2 - 2 * part, part > 0.5 and 0.8 or 1.6 * part, 0)
    return health, most
end

-- Only known of the one the camera follows, and of no use at the highest level
local function SetExperience(cell, name)
    local most = UnitXPMax("player")
    local bar = cell.xp
    if cell.raid or name ~= watched or not most or most <= 0 or UnitLevel("player") >= 60 then
        bar:Hide()
        cell.target:SetPoint("TOPLEFT", cell.power, "BOTTOMLEFT", 0, -3)
        return
    end
    local xp = UnitXP("player")
    bar:SetMinMaxValues(0, most)
    bar:SetValue(xp)
    bar.text:SetText(xp .. " / " .. most .. "  (" .. math.floor(100 * xp / most) .. "%)")
    bar:Show()
    cell.target:SetPoint("TOPLEFT", bar, "BOTTOMLEFT", 0, -3)
end

-- "12,0,300": seconds left, 0 for no end
local function ReadTimes(list)
    local ends = {}
    for seconds in string.gfind(list, "%d+") do
        local left = tonumber(seconds)
        table.insert(ends, left > 0 and GetTime() + left or 0)
    end
    return ends
end

local function TimeLeft(left)
    if left >= 3600 then return math.floor(left / 3600 + 0.5) .. "h" end
    if left >= 60 then return math.floor(left / 60 + 0.5) .. "m" end
    return math.ceil(left) .. ""
end

-- The icons of a unit: buffs first, debuffs in rows of their own below, in a red border, both with stacks and time left
local ICON, ROW, MOST = 22, 8, 16

local function AuraIcon(strip, index)
    if strip.icons[index] then return strip.icons[index] end

    local icon = CreateFrame("Frame", nil, strip)
    icon:SetWidth(ICON)
    icon:SetHeight(ICON)
    icon.border = icon:CreateTexture(nil, "BACKGROUND")
    icon.border:SetPoint("TOPLEFT", icon, "TOPLEFT", -2, 2)
    icon.border:SetPoint("BOTTOMRIGHT", icon, "BOTTOMRIGHT", 2, -2)
    icon.texture = icon:CreateTexture(nil, "ARTWORK")
    icon.texture:SetAllPoints(icon)
    icon.count = Text(icon, 10, "RIGHT")
    icon.count:SetPoint("BOTTOMRIGHT", icon, "BOTTOMRIGHT", 1, 0)
    icon.time = Text(icon, 9, "CENTER")
    icon.time:SetPoint("TOP", icon, "BOTTOM", 0, -2)
    strip.icons[index] = icon
    return icon
end

local function AuraStrip()
    local strip = CreateFrame("Frame", nil, UIParent)
    strip:SetWidth(ROW * (ICON + 6))
    strip:SetHeight(1)
    strip.icons = {}
    return strip
end

local function FillAuras(strip, unit, known)
    if not unit or not UnitExists(unit) then strip:Hide() return end

    local used, top = 0, 0
    for half, read in ipairs({ UnitBuff, UnitDebuff }) do
        local count = 0
        while count < MOST and read(unit, count + 1) do count = count + 1 end
        -- the times come apart from the auras: with another number of them, they are of other auras
        local all = count
        while read(unit, all + 1) do all = all + 1 end
        local ends = known and known.name == UnitName(unit) and known[half]
        if ends and table.getn(ends) ~= all then ends = nil end

        for i = 1, count do
            local texture, stacks = read(unit, i)
            used = used + 1
            local icon = AuraIcon(strip, used)
            local row = math.floor((i - 1) / ROW)
            icon:ClearAllPoints()
            icon:SetPoint("TOPLEFT", strip, "TOPLEFT", (i - 1 - row * ROW) * (ICON + 6), -top - row * (ICON + 16))
            icon.texture:SetTexture(texture)
            if half == 1 then icon.border:SetTexture(0, 0, 0, 0.8) else icon.border:SetTexture(0.9, 0.1, 0.1, 1) end
            icon.count:SetText(stacks and stacks > 1 and stacks or "")
            local left = ends and ends[i] > 0 and ends[i] - GetTime()
            icon.time:SetText(left and left > 0 and TimeLeft(left) or "")
            icon:Show()
        end
        top = top + math.ceil(count / ROW) * (ICON + 16)
    end
    for i = used + 1, table.getn(strip.icons) do strip.icons[i]:Hide() end
    strip:Show()
end

local function Fill(cell, unit)
    local _, class = UnitClass(unit)
    local color = class and RAID_CLASS_COLORS and RAID_CLASS_COLORS[class] or { r = 1, g = 1, b = 1 }
    local name = UnitName(unit)
    cell.name:SetText(name)
    cell.name:SetTextColor(color.r, color.g, color.b)
    local level = UnitLevel(unit)
    cell.level:SetText(not cell.raid and level and level > 0 and level or "")

    local health, most = SetHealth(cell.health, unit)
    local state = not UnitIsConnected(unit) and "offline" or UnitIsDeadOrGhost(unit) and "dead" or nil
    cell.health.text:SetText(state or not cell.raid and health .. " / " .. most or "")
    SetPower(cell.power, unit)
    cell.power.text:SetText(not cell.raid and UnitManaMax(unit) > 0 and UnitMana(unit) or "")

    SetExperience(cell, name)

    local target = unit .. "target"
    cell.target:SetText(not cell.raid and UnitExists(target) and "> " .. (UnitName(target) or "") or "")

    local used = 0
    if not cell.raid and name ~= watched then               -- the watched one has its own, larger ones
        for i = 1, 16 do
            local texture = UnitDebuff(unit, i)
            if not texture or used >= AURAS then break end
            used = used + 1
            cell.auras[used]:SetTexture(texture)
            cell.auras[used]:SetVertexColor(1, 0.5, 0.5)
        end
        for i = 1, 16 do
            local texture = UnitBuff(unit, i)
            if not texture or used >= AURAS then break end
            used = used + 1
            cell.auras[used]:SetTexture(texture)
            cell.auras[used]:SetVertexColor(1, 1, 1)
        end
    end
    for i = 1, AURAS do
        if i <= used then cell.auras[i]:Show() else cell.auras[i]:Hide() end
    end

    if name == watched then
        cell:SetBackdropBorderColor(1, 0.82, 0)
    else
        cell:SetBackdropBorderColor(0.4, 0.4, 0.4)
    end
end

local title = Text(UIParent, 14)
title:SetPoint("TOPLEFT", UIParent, "TOPLEFT", 14, -16)

local enemy = Panel("SpectatorTarget", UIParent)
enemy:SetWidth(300)
enemy:SetHeight(62)
enemy:SetPoint("TOP", UIParent, "TOP", 0, -14)
enemy:SetBackdropBorderColor(0.4, 0.4, 0.4)
enemy.name = Text(enemy, 13, "CENTER")
enemy.name:SetPoint("TOP", enemy, "TOP", 0, -7)
enemy.health = Bar(enemy, 16)
enemy.health:SetPoint("TOPLEFT", enemy, "TOPLEFT", 8, -24)
enemy.health:SetPoint("TOPRIGHT", enemy, "TOPRIGHT", -8, -24)
enemy.health.text = Text(enemy.health, 11, "CENTER")
enemy.health.text:SetPoint("CENTER", enemy.health, "CENTER", 0, 0)
enemy.target = Text(enemy, 10, "CENTER")
enemy.target:SetPoint("BOTTOM", enemy, "BOTTOM", 0, 7)
enemy:Hide()
enemy.auras = AuraStrip()
enemy.auras:SetPoint("TOP", enemy, "BOTTOM", 0, -6)

local ownAuras = AuraStrip()

local function FillEnemy(unit)
    FillAuras(enemy.auras, unit, times.target)
    if not unit or not UnitExists(unit) then enemy:Hide() return end
    local level = UnitLevel(unit) or 0
    local rank = UnitClassification(unit)
    enemy.name:SetText((UnitName(unit) or "") .. "  " .. (level > 0 and level or "??") .. (rank and rank ~= "normal" and " " .. rank or ""))
    local health, most = SetHealth(enemy.health, unit)
    enemy.health.text:SetText(health <= 0 and "dead" or health .. " / " .. most .. "  (" .. math.ceil(100 * health / most) .. "%)")
    local its = unit .. "target"
    enemy.target:SetText(UnitExists(its) and "> " .. (UnitName(its) or "") or "")
    enemy:Show()
end

local function Update()
    local units = {}
    local rows = {}
    for i = 1, GetNumRaidMembers() do
        local unit = "raid" .. i
        local name, _, group = GetRaidRosterInfo(i)
        if name and not UnitIsUnit(unit, "player") then table.insert(units, { unit = unit, name = name, group = group or 1 }) end
    end

    local raid = table.getn(units) > 5
    local enemyUnit, watchedUnit
    for index, member in ipairs(units) do
        local cell = Cell(index)
        local row = rows[member.group] or 0
        rows[member.group] = row + 1
        Place(cell, index, raid, member.group - 1, row)
        shown[index] = member.name
        Fill(cell, member.unit)
        cell:Show()
        if member.name == watched then
            watchedUnit, enemyUnit = member.unit, member.unit .. "target"
            ownAuras:ClearAllPoints()
            if raid then                                    -- the cells of the other groups are beside it
                ownAuras:SetPoint("BOTTOM", UIParent, "BOTTOM", 0, 120)
            else
                ownAuras:SetPoint("TOPLEFT", cell, "TOPRIGHT", 8, -4)
            end
        end
    end
    for index = table.getn(units) + 1, table.getn(cells) do
        cells[index]:Hide()
        shown[index] = nil
    end

    title:SetText(watched and table.getn(units) > 0 and "Spectating " .. watched .. "   " .. (GetRealZoneText() or "") or "Not spectating")
    -- five and more columns of a raid reach the middle of the screen
    local low = false
    for group in pairs(rows) do if group > 4 then low = true end end
    enemy:SetPoint("TOP", UIParent, "TOP", 0, low and -264 or -14)
    FillEnemy(enemyUnit)
    FillAuras(ownAuras, watchedUnit, times.self)
end

local frame = CreateFrame("Frame", "SpectatorFrame", UIParent)
frame:RegisterEvent("CHAT_MSG_ADDON")
frame:RegisterEvent("PLAYER_ENTERING_WORLD")
frame:SetScript("OnEvent", function()
    if event == "CHAT_MSG_ADDON" then
        if arg1 == "Spectate" then
            watched = arg2
        elseif arg1 == "SpectateAuras" then
            local _, _, who, name, buffs, debuffs = string.find(arg2, "^(%a+)\t([^\t]*)\t([%d,]*)\t([%d,]*)$")
            if who then times[who] = { name = name, ReadTimes(buffs), ReadTimes(debuffs) } end
        end
    else
        HideStock()
        BindKeys()
    end
end)
local since = 0
frame:SetScript("OnUpdate", function()
    since = since + arg1
    if since < 0.1 then return end
    since = 0
    Update()
end)
