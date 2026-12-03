--[[
Get books: books from Daf onto this Kindle, from the bar's Get tab (or Tools → Daf → Get books).

Across the top: Not on this Kindle, Hardcover, Free and Shelfmark, then the search. Not on this
Kindle is Daf's books with a file that aren't here, the ones being read and wanted first (GET
/api/kindle/library); a search narrows them. The other three are Add a book's places, searched by
Daf (GET /api/kindle/find?src=hc|free|sm), each result saying what Daf has of it. A Shelfmark book
that needs one of its files picked first opens them as a list (GET /api/kindle/releases), with ‹ to
go back.

A tap asks which shelf, then Daf does it (POST /api/kindle/get, daf/kindlefetch.py):
  now    Daf has the book: it's in the Kindle's queue, and the inbox sync (inbox.lua) starts at once
  later  a free book or a Shelfmark file goes to Calibre first; the inbox is asked again every
         minute for a while, and it comes in once Calibre has it
  want   a Hardcover book Daf has no file for: on Want to read, and on the Kindle when the file comes
Searches run in a background process behind a message that a tap cancels.
]]
local ButtonDialog = require("ui/widget/buttondialog")
local InfoMessage = require("ui/widget/infomessage")
local InputDialog = require("ui/widget/inputdialog")
local Trapper = require("ui/trapper")
local UIManager = require("ui/uimanager")
local logger = require("logger")
local util = require("util")
local _ = require("gettext")
local Canvas = require("canvas")
local Inbox = require("inbox")
local C = Canvas.C
local px, SERIF, SANS, MID, SOFT, WHITE = C.px, C.SERIF, C.SANS, C.MID, C.SOFT, C.WHITE

local TABS = { { "lib", _("Not on this Kindle") }, { "hc", _("Hardcover") }, { "free", _("Free") }, { "sm", _("Shelfmark") } }

local GetBooks = Canvas:extend{
    name = "daf_getbooks",
}

local function enc(s)
    return (tostring(s or ""):gsub("[^%w%-_.~]", function(ch) return string.format("%%%02X", ch:byte()) end))
end

function GetBooks:init()
    self.tab = self.tab or "lib"
    self.q = { lib = "", hc = "", free = "", sm = "" }
    self.results, self.failed, self.page = nil, {}, 1
    self.files = nil                     -- a Shelfmark book's files: {title, results}
    Canvas.init(self)
end

function GetBooks:onShow()
    Canvas.onShow(self)
    UIManager:nextTick(function() self:load() end)
end

-- ---------------------------------------------------------------- talking to Daf

-- Daf's answer to a GET or POST, or nil and what went wrong. slow: in a background process behind
-- a message (a tap on it stops it); only from inside Trapper:wrap.
function GetBooks:ask(method, path, body, slow)
    local daf = self.daf
    if not daf:configured() then return nil, _("Daf isn't set up on this Kindle yet.") end
    local url, token = daf.settings:readSetting("url"), daf.settings:readSetting("token")
    local function go()
        local res, code, detail = daf.http(method, url .. path, token, body, slow and 120 or 30)
        if res then return { ok = res } end
        return { code = code, detail = detail }
    end
    local out
    if slow then
        local done, r = Trapper:dismissableRunInSubprocess(go, slow)    -- its message; a tap stops it
        if not done then return nil, nil end
        out = r
    else
        out = go()
    end
    if type(out) ~= "table" then return nil, _("Couldn't reach Daf.") end
    if out.ok then return out.ok end
    if type(out.detail) == "string" and out.detail ~= "" then return nil, out.detail end
    return nil, out.code and type(out.code) == "number" and string.format(_("Daf answered %d."), out.code) or _("Couldn't reach Daf.")
end

local function say(text, secs)
    UIManager:show(InfoMessage:new{ text = text, timeout = secs or 4 })
end

function GetBooks:load()
    local NetworkMgr = require("ui/network/manager")
    NetworkMgr:runWhenOnline(function() Trapper:wrap(function() self:fetch() end) end)
end

function GetBooks:fetch()
    local q = self.q[self.tab]
    local res, err
    if self.tab == "lib" then
        res, err = self:ask("GET", "/api/kindle/library?q=" .. enc(q))
    elseif q == "" then
        self.results, self.failed, self.page = nil, {}, 1
        return self:update()
    else
        res, err = self:ask("GET", "/api/kindle/find?src=" .. self.tab .. "&q=" .. enc(q), nil, _("Searching…"))
    end
    if not res then
        if err then say(err) end
        return
    end
    self.results, self.failed, self.page, self.files = res.results or {}, res.failed or {}, 1, nil
    self:update()
end

-- ---------------------------------------------------------------- a tap

-- Which shelf: the Kindle's own folders, Books first.
function GetBooks:pickShelf(item, then_do)
    local names = {}
    for _i, f in ipairs(C.folders(C.homeDir())) do
        if f.name ~= "Books" then table.insert(names, f.name) end
    end
    table.insert(names, 1, "Books")
    local dialog
    local buttons, row = {}, {}
    for _i, n in ipairs(names) do
        local name = n
        table.insert(row, { text = name, callback = function() UIManager:close(dialog); then_do(name) end })
        if #row == 2 then table.insert(buttons, row); row = {} end
    end
    if #row > 0 then table.insert(buttons, row) end
    table.insert(buttons, { { text = _("Cancel"), callback = function() UIManager:close(dialog) end } })
    dialog = ButtonDialog:new{
        title = C.shortTitle(item.title),
        title_align = "center",
        buttons = buttons,
        rows_per_page = 8,
    }
    UIManager:show(dialog)
end

function GetBooks:act(item)
    if (item.state or "") ~= "" and (item.button or "") == "" then return end
    local d = item["do"] or {}
    if d.kind == "smbook" then
        return Trapper:wrap(function() self:openFiles(item) end)
    end
    self:pickShelf(item, function(shelf)
        Trapper:wrap(function() self:get(item, shelf) end)
    end)
end

function GetBooks:openFiles(item)
    local d = item["do"]
    local res, err = self:ask("GET", "/api/kindle/releases?provider=" .. enc(d.provider) .. "&id=" .. enc(d.id) ..
                              "&title=" .. enc(d.title) .. "&author=" .. enc(d.author), nil, _("Finding its files…"))
    if not res then
        if err then say(err) end
        return
    end
    self.files = { title = item.title, results = res.results or {}, failed = res.failed or {}, page = 1 }
    self:update()
end

function GetBooks:get(item, shelf)
    local res, err = self:ask("POST", "/api/kindle/get", { ["do"] = item["do"], shelf = shelf }, (item["do"].kind == "book") and nil or _("Asking Daf…"))
    if not res then
        if err then say(err, 5) end
        return
    end
    item.button = ""
    if res.when == "now" then
        item.state = _("Waiting")
        say(_("On its way"), 2)
        self.daf:inboxNow()
    elseif res.when == "later" then
        item.state = _("Coming")
        say(_("Coming once Calibre has it"), 3)
        self.daf:watchInbox(10)
    else
        item.state = _("In Daf")
        say(_("In Daf. It comes once Daf has the file"), 4)
    end
    self:update()
end

-- ---------------------------------------------------------------- the screen

function GetBooks:list()
    if self.files then return self.files.results, self.files.failed end
    return self.results or {}, self.failed or {}
end

function GetBooks:searchBox()
    local tab = self.tab
    local input
    input = InputDialog:new{
        title = tab == "lib" and _("Search Daf") or tab == "hc" and _("Search Hardcover") or tab == "free" and _("Search Standard Ebooks and Gutenberg") or _("Search Shelfmark"),
        input = self.q[tab],
        input_hint = _("Title or author"),
        buttons = { {
            { text = _("Cancel"), id = "close", callback = function() UIManager:close(input) end },
            { text = _("Search"), is_enter_default = true, callback = function()
                self.q[tab] = util.trim(input:getInputText() or "")
                UIManager:close(input)
                self.files = nil
                self:load()
            end },
        } },
    }
    UIManager:show(input)
    input:onShowKeyboard()
end

function GetBooks:pickTab(key)
    if key == self.tab and not self.files then return self:searchBox() end
    self.tab, self.files = key, nil
    if key ~= "lib" and self.q[key] == "" and self.q[self.last_tab or "lib"] ~= "" then
        self.q[key] = self.q[self.last_tab or "lib"]      -- the same words, somewhere else
    end
    self.last_tab = key
    self.results, self.failed, self.page = nil, {}, 1
    self:update()
    if key ~= "lib" and self.q[key] == "" then return self:searchBox() end
    self:load()
end

function GetBooks:layout()
    self.ops, self.taps, self.wants = {}, {}, {}
    local W = self.dimen.w
    local L, R = px(56), W - px(56)
    local inner = R - L
    local y = self:statusLine()
    local nav_top = self:navBar("get")

    y = y + px(26)
    if self.files then
        self:text("‹", SERIF, 64, L, y - px(6))
        self:tap(0, y - px(20), px(140), px(110), function() self.files = nil; self:update() end)
        self:text(C.shortTitle(self.files.title), SERIF, 50, L + px(56), y, { bold = true, max_w = inner - px(56) })
        y = y + px(96)
    else
        self:text(_("Get books"), SERIF, 58, L, y - px(4), { bold = true })
        y = y + px(96)
        -- the four places
        local cx = L
        for _i, t in ipairs(TABS) do
            local on = self.tab == t[1]
            local w = self:measure(t[2], SANS, 24, on) + px(48)
            self:pill(cx, y, w, px(56), on)
            self:text(t[2], SANS, 24, cx + math.floor(w / 2), y + px(14), { align = "center", bold = on, color = on and WHITE or nil })
            local key = t[1]
            self:tap(cx, y - px(6), w, px(68), function() self:pickTab(key) end)
            cx = cx + w + px(14)
        end
        y = y + px(80)
        -- the search
        local q = self.q[self.tab]
        self:frame(L, y, inner, px(64), px(2), px(14))
        self:text(q ~= "" and q or _("Search"), SANS, 25, L + px(22), y + px(16), { color = (q == "") and MID or nil, max_w = inner - px(140) })
        if q ~= "" then
            self:text("×", SANS, 34, R - px(30), y + px(8), { align = "center" })
            self:tap(R - px(90), y, px(90), px(64), function() self.q[self.tab] = ""; self.files = nil; if self.tab == "lib" then self:load() else self.results = nil; self:update() end end)
        end
        self:tap(L, y, inner - (q ~= "" and px(90) or 0), px(64), function() self:searchBox() end)
        y = y + px(84)
    end

    local list, failed = self:list()
    if failed and #failed > 0 then
        self:text(table.concat(failed, ", ") .. " " .. _("didn't answer"), SANS, 22, L, y, { color = MID, max_w = inner })
        y = y + px(40)
    end

    local row_h, pager_h = px(118), px(64)
    local per = math.max(1, math.floor((nav_top - pager_h - px(10) - y) / row_h))
    local pages = math.max(1, math.ceil(#list / per))
    local page = self.files and self.files.page or self.page
    if page > pages then page = pages end
    local bw = px(200)
    for i = 1, per do
        local item = list[(page - 1) * per + i]
        if not item then break end
        local ry = y + (i - 1) * row_h
        local has_button = (item.button or "") ~= ""
        local text_w = inner - (has_button and (bw + px(24)) or px(0))
        local right = ""
        if not has_button and (item.state or "") ~= "" then
            right = item.state
            text_w = inner - self:measure(right, SANS, 22, true) - px(24)
        end
        self:text(item.title or "", SERIF, 30, L, ry + px(16), { bold = true, max_w = text_w })
        local sub = item.sub or ""
        if has_button and (item.state or "") ~= "" then sub = (sub ~= "" and (sub .. " · ") or "") .. item.state end
        self:text(sub, SANS, 22, L, ry + px(66), { color = MID, max_w = text_w })
        if has_button then
            local filled = item.button == "Get"
            self:pill(R - bw, ry + px(26), bw, px(62), filled)
            self:text(item.button, SANS, 24, R - math.floor(bw / 2), ry + px(42), { align = "center", bold = true, color = filled and WHITE or nil })
        elseif right ~= "" then
            self:text(right, SANS, 22, R, ry + px(44), { align = "right", bold = true, color = MID })
        end
        if i < per and list[(page - 1) * per + i + 1] then self:rect(L, ry + row_h - px(2), inner, px(2), SOFT) end
        local it = item
        self:tap(L, ry, inner, row_h, function() self:act(it) end)
    end

    if self.results == nil and not self.files then
        if self.tab ~= "lib" and self.q[self.tab] == "" then
            -- nothing asked yet: the search box is the way in
        else
            self:box(_("Asking Daf…"), SERIF, 30, L, y + px(60), inner, 1, { align = "center", color = MID })
        end
    elseif #list == 0 then
        self:box(self.tab == "lib" and self.q.lib == "" and not self.files and _("Everything in Daf is on this Kindle.") or _("Nothing found."),
                 SERIF, 30, L, y + px(60), inner, 2, { align = "center", color = MID })
    end

    if pages > 1 then
        local py = nav_top - pager_h
        local mid = math.floor(W / 2)
        self:text("‹", SERIF, 46, mid - px(150), py + px(2), { align = "center" })
        self:text(string.format(_("%d of %d"), page, pages), SANS, 24, mid, py + px(14), { align = "center" })
        self:text("›", SERIF, 46, mid + px(150), py + px(2), { align = "center" })
        self:tap(mid - px(260), py, px(200), pager_h, function() self:turn(-1) end)
        self:tap(mid + px(60), py, px(200), pager_h, function() self:turn(1) end)
    end
    self.pages = pages
end

function GetBooks:onPageSwipe(ges)
    if ges.direction == "west" then self:turn(1)
    elseif ges.direction == "east" then self:turn(-1) end
    return true
end

function GetBooks:turn(d)
    local holder = self.files or self
    local p = (holder.page or 1) + d
    if p >= 1 and p <= (self.pages or 1) then holder.page = p; self:update() end
end

function GetBooks:onClose()
    if self.files then
        self.files = nil
        self:update()
        return true
    end
    return Canvas.onClose(self)
end

return GetBooks
