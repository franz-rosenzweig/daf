--[[
Daf's edits to a book's details, on the Kindle. A book's title, authors, series and cover edited in
Daf change Calibre's copy of the file, not the Kindle's, so on each Wi-Fi sync (not the one as the
Kindle goes to sleep) the plugin asks Daf what it calls every book on the Kindle (GET
/api/kindle/details, by KOReader's fingerprint; "same" when nothing has changed since the last
answer) and keeps what it saw in settings/daf_meta.lua.

A book seen for the first time is only noted. When one changes after that, the change is set as the
book's own details in KOReader (custom_metadata.lua and cover.jpg beside its notes, as Book
information → Set custom does), so the file, its place, highlights and statistics stay as they are.
A detail only changes on the Kindle when the Kindle was showing Daf's old one: a book Daf has tied
to the wrong file, or one renamed on the Kindle by hand, is left alone. A new cover comes from
/api/cover/<id>, and the plugin's own small covers of that book are made again (covers.lua).
]]
local DataStorage = require("datastorage")
local DocSettings = require("docsettings")
local Event = require("ui/event")
local LuaSettings = require("luasettings")
local UIManager = require("ui/uimanager")
local lfs = require("libs/libkoreader-lfs")
local logger = require("logger")
local util = require("util")
local Covers = require("covers")

local Meta = {}
local PROPS = { "title", "authors", "series", "series_index" }

-- A detail as KOReader keeps it: authors one a line, a series number a number, nothing for empty.
local function ko(book, k)
    local v = book[k]
    if k == "authors" then v = type(v) == "table" and table.concat(v, "\n") or v end
    if k == "series_index" then return tonumber(v) end
    if v == nil or v == "" then return nil end
    return tostring(v)
end

-- For comparing: no case, spaces, punctuation, "and" or "&"; a number as a number.
local function norm(v)
    if v == nil then return "" end
    if type(v) == "number" then return string.format("%g", v) end
    v = tostring(v):lower():gsub("%s+and%s+", " ")
    return (v:gsub("[%s%p]+", ""))
end

-- What KOReader shows for the book now, and its own details from the file.
local function props(file)
    local FBI = require("apps/filemanager/filemanagerbookinfo")
    local ok, shown = pcall(FBI.getDocProps, { ui = {} }, file, nil, false)
    if not ok or type(shown) ~= "table" then return nil end
    local cm = DocSettings:findCustomMetadataFile(file)
    local original = cm and DocSettings.openSettingsFile(cm):readSetting("doc_props")
    if not original then
        original = {}
        for k, v in pairs(shown) do if k ~= "display_title" then original[k] = v end end
    end
    return shown, original, cm
end

-- The details that changed in Daf, onto the book in KOReader. → whether anything was set.
function Meta.apply(file, old, new)
    local shown, original, cm = props(file)
    if not shown then return false end
    local changes = {}
    for _i, k in ipairs(PROPS) do
        local nv, ov = ko(new, k), ko(old, k)
        if nv ~= nil and norm(nv) ~= norm(ov) and norm(shown[k]) == norm(ov) then changes[k] = nv end
    end
    if next(changes) == nil then return false end
    local s = cm and DocSettings.openSettingsFile(cm) or DocSettings.openSettingsFile()
    if not cm then s:saveSetting("doc_props", original) end
    local custom = s:readSetting("custom_props", {})
    for k, v in pairs(changes) do
        if norm(v) == norm(original[k]) then custom[k] = nil else custom[k] = v end
    end
    if next(custom) == nil then
        if cm then
            os.remove(cm)
            DocSettings.removeSidecarDir(util.splitFilePathName(cm))
        end
    else
        s:flushCustomMetadata(file)
    end
    return true
end

-- Daf's cover for the book, as its own cover in KOReader.
function Meta.cover(file, md5, id, url, token)
    local http = require("socket.http")
    local ltn12 = require("ltn12")
    local socketutil = require("socketutil")
    local dir = DataStorage:getDataDir() .. "/cache"
    util.makePath(dir)
    local tmp = dir .. "/daf-cover-in.jpg"
    local f = io.open(tmp, "wb")
    if not f then return false end
    local enc = tostring(id):gsub("[^%w%-_.~]", function(ch) return string.format("%%%02X", ch:byte()) end)
    socketutil:set_timeout(10, 60)
    local ok, code = http.request{ url = url .. "/api/cover/" .. enc, headers = { ["Authorization"] = "Bearer " .. token },
                                   sink = ltn12.sink.file(f) }
    socketutil:reset_timeout()
    local size = lfs.attributes(tmp, "size") or 0
    if not ok or code ~= 200 or size < 100 then
        os.remove(tmp)
        return false
    end
    local old = DocSettings:findCustomCoverFile(file)
    if old then os.remove(old) end
    local done = DocSettings:flushCustomCover(file, tmp)
    os.remove(tmp)
    if done then Covers.forget(md5, file) end
    return done
end

-- On the Wi-Fi sync. request is main.lua's.
function Meta.sync(daf, request)
    local url, token = daf.settings:readSetting("url"), daf.settings:readSetting("token")
    if not (url and token) then return end
    local store = LuaSettings:open(DataStorage:getSettingsDir() .. "/daf_meta.lua")
    local seen = store:readSetting("books") or {}
    local res = request("GET", url .. "/api/kindle/details?since=" .. (store:readSetting("sig") or ""), token)
    if type(res) ~= "table" or res.same or type(res.books) ~= "table" then return end
    local home = require("canvas").C.homeDir()
    local changed, covers = {}, 0
    for _i, b in ipairs(res.books) do
        local old = b.md5 and seen[b.md5]
        local file = home .. "/" .. tostring(b.path or "")
        if old and b.path and lfs.attributes(file, "mode") == "file" then
            local ok, did = pcall(Meta.apply, file, old, b)
            if not ok then logger.warn("[Daf] meta:", did) end
            local got = false
            if b.cover ~= "" and old.cover and old.cover ~= b.cover then
                local ok_c
                ok_c, got = pcall(Meta.cover, file, b.md5, b.id, url, token)
                got = ok_c and got
                if got then covers = covers + 1 end
            end
            if (ok and did) or got then table.insert(changed, file) end
        end
        if b.md5 then
            seen[b.md5] = { title = b.title, authors = b.authors, series = b.series, series_index = b.series_index, cover = b.cover }
        end
    end
    store:saveSetting("books", seen)
    store:saveSetting("sig", res.sig)
    store:flush()
    if #changed > 0 then
        logger.info("[Daf] meta:", #changed, "books changed in Daf,", covers, "of them with a new cover")
        for _i, file in ipairs(changed) do UIManager:broadcastEvent(Event:new("InvalidateMetadataCache", file)) end
        UIManager:broadcastEvent(Event:new("BookMetadataChanged"))
        pcall(function() require("canvas").C.refreshShown() end)
    end
end

return Meta
